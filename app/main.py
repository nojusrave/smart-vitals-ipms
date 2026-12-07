"""MedLink IPMS API (R3, R4, R5, R6, R9, R10, R11).

    Sensor feed  --POST /api/vitals-->  validate (R9) -> classify (R3+R10) -> store (R6)
                                        -> Critical? raise ONE alert to the assigned clinician (R4)
    Dashboard    --Bearer token-->      only that clinician's patients (R5)

Run from the project folder:
    python -m uvicorn app.main:app --port 8000
Interactive docs: http://localhost:8000/docs
"""

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, model_validator

from app import auth
from app.classifier import Classifier
from app.store import VITAL_COLS, Store, now_iso
from src.vitals import VITAL_LABELS, check_ranges

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "private" / "ipms.db"  # git-ignored

log = logging.getLogger("medlink.api")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


# ---------------------------------------------------------------------------
# Request / response shapes
# ---------------------------------------------------------------------------
class Reading(BaseModel):
    """One message from a wearable (same shape the simulator sends)."""
    message_id: str = Field(min_length=1, max_length=100)
    patient_id: str = Field(pattern=r"^P\d{3}$")
    risk_group: str = Field(default="Medium", pattern=r"^(Low|Medium|High)$")  # R1
    diabetic: bool = False
    timestamp: datetime  # when the reading was TAKEN
    heart_rate: float | None = None
    spo2: float | None = None
    systolic: float | None = None
    diastolic: float | None = None
    temperature: float | None = None
    blood_glucose: float | None = None


class LoginRequest(BaseModel):
    clinician_id: str
    passcode: str


class Thresholds(BaseModel):
    hr_max: float | None = Field(None, ge=60, le=220)
    spo2_min: float | None = Field(None, ge=70, le=99)
    temp_max: float | None = Field(None, ge=36.5, le=42)
    sys_max: float | None = Field(None, ge=90, le=250)
    sys_min: float | None = Field(None, ge=50, le=150)
    dia_max: float | None = Field(None, ge=60, le=150)
    glu_min: float | None = Field(None, ge=30, le=200)
    glu_max: float | None = Field(None, ge=80, le=500)

    @model_validator(mode="after")
    def ranges_make_sense(self):
        if self.sys_min is not None and self.sys_max is not None and self.sys_min >= self.sys_max:
            raise ValueError("sys_min must be below sys_max")
        if self.glu_min is not None and self.glu_max is not None and self.glu_min >= self.glu_max:
            raise ValueError("glu_min must be below glu_max")
        return self


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
def create_app(db_path=None) -> FastAPI:
    db_path = Path(db_path or os.environ.get("MEDLINK_DB", DEFAULT_DB))
    db_path.parent.mkdir(parents=True, exist_ok=True)
    store = Store(db_path)
    classifier = Classifier()
    if not classifier.loaded:
        log.warning("No saved model found: classifying with thresholds only. Run notebook 01.")

    app = FastAPI(
        title="MedLink IPMS API",
        description="Receives simulated vital-sign readings, classifies them, stores them and "
                    "raises alerts to the assigned clinician. Simulated data only.",
        version="1.0",
    )
    app.state.store = store
    bearer = HTTPBearer(auto_error=False)

    def current_clinician(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
        cid = auth.clinician_for_token(creds.credentials) if creds else None
        if cid is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in first",
                                headers={"WWW-Authenticate": "Bearer"})
        return cid

    def own_patient(patient_id: str, cid: str = Depends(current_clinician)) -> str:
        """R5: a clinician may only see their own patients (T4: others get 403)."""
        if not auth.can_view(cid, patient_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not one of your patients")
        return patient_id

    # --- health -----------------------------------------------------------
    @app.get("/api/health", tags=["system"])
    def health():
        return {"status": "ok", "model": classifier.name, "critical_cutoff": classifier.cutoff}

    # --- ingestion (R2, R3, R4, R9) ------------------------------------------
    @app.post("/api/vitals", tags=["sensor feed"])
    def ingest(reading: Reading, x_device_key: str | None = Header(default=None)):
        if not auth.device_key_ok(x_device_key):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown device")
        if reading.patient_id not in auth.CLINICIAN_FOR:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown patient")

        r = reading.model_dump()
        ts = reading.timestamp
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        r["timestamp"] = ts.astimezone(timezone.utc).isoformat()
        if not r["diabetic"]:
            r["blood_glucose"] = None  # glucose is only monitored for diabetic patients

        with store.lock:
            store.bump("received")
            # R9 / T10: same message twice -> accepted (so the sensor stops retrying) but ignored
            if store.has_message(r["message_id"]):
                store.bump("duplicates")
                store.db.commit()
                return {"message_id": r["message_id"], "duplicate": True, "stored": False,
                        "alert_id": None}

            # R9 / T9: impossible values are sensor errors, never evidence of a Critical state
            r, errors = check_ranges(r)
            if errors:
                store.bump("sensor_errors", len(errors))

            # R9 / T8: a late reading is stored by the time it was taken
            newest = store.newest_timestamp(r["patient_id"])
            r["late"] = int(newest is not None and r["timestamp"] < newest)
            if r["late"]:
                store.bump("late")

            # R3 + R10
            final, per_vital, model_st, rule_st, p_crit = classifier.classify(
                r, store.thresholds(r["patient_id"]))
            r.update(
                received_at=now_iso(), sensor_error="; ".join(errors) or None,
                status=final, model_status=model_st, p_critical=p_crit, rule_status=rule_st,
                vital_status=json.dumps(per_vital), diabetic=int(r["diabetic"]),
            )
            store.insert_reading(r)

            # R4: one alert per Critical reading, to the assigned clinician
            alert_id = None
            if final == "Critical":
                reasons = [VITAL_LABELS[k] for k, s in per_vital.items() if s == "Critical"]
                if model_st == "Critical" and rule_st != "Critical":
                    reasons.append("ML model")
                alert_id = f"A-{r['message_id']}"
                clinician = auth.CLINICIAN_FOR[r["patient_id"]]
                store.insert_alert({
                    "alert_id": alert_id, "message_id": r["message_id"],
                    "patient_id": r["patient_id"], "clinician_id": clinician,
                    "timestamp": r["timestamp"], "raised_at": r["received_at"],
                    "reason": ", ".join(reasons),
                    "vitals": json.dumps({c: r[c] for c in VITAL_COLS}),
                })
                store.bump("alerts")
                log.warning("ALERT %s -> %s: %s Critical (%s) at %s", alert_id, clinician,
                            r["patient_id"], ", ".join(reasons), r["timestamp"])
            store.db.commit()

        return {"message_id": r["message_id"], "duplicate": False, "stored": True,
                "status": final, "model_status": model_st, "p_critical": p_crit, "late": bool(r["late"]),
                "sensor_error": r["sensor_error"], "alert_id": alert_id}

    # --- clinicians (R5) --------------------------------------------------------
    @app.post("/api/login", tags=["clinician"])
    def login(body: LoginRequest):
        token = auth.login(body.clinician_id.strip(), body.passcode)
        if token is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid clinician ID or passcode")
        c = auth.CLINICIANS[body.clinician_id.strip()]
        return {"token": token, "clinician_id": body.clinician_id.strip(), "name": c["name"],
                "patients": c["patients"]}

    @app.post("/api/logout", tags=["clinician"])
    def logout(creds: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if creds:
            auth.logout(creds.credentials)
        return {"ok": True}

    @app.get("/api/me", tags=["clinician"])
    def me(cid: str = Depends(current_clinician)):
        c = auth.CLINICIANS[cid]
        return {"clinician_id": cid, "name": c["name"], "patients": c["patients"]}

    @app.get("/api/patients", tags=["clinician"])
    def patients(cid: str = Depends(current_clinician)):
        return store.caseload(auth.CLINICIANS[cid]["patients"])

    @app.get("/api/patients/{patient_id}/readings", tags=["clinician"])
    def readings(patient_id: str = Depends(own_patient), limit: int | None = None):
        """R6 / T5: the patient's readings, in the order they were taken."""
        return store.readings(patient_id, limit)

    @app.get("/api/patients/{patient_id}/alerts", tags=["clinician"])
    def patient_alerts(patient_id: str = Depends(own_patient)):
        return store.alerts(patient_id=patient_id)

    @app.get("/api/alerts", tags=["clinician"])
    def my_alerts(cid: str = Depends(current_clinician)):
        """R4: every alert sent to the signed-in clinician, newest first."""
        return store.alerts(clinician_id=cid)

    @app.post("/api/alerts/{alert_id}/acknowledge", tags=["clinician"])
    def acknowledge(alert_id: str, cid: str = Depends(current_clinician)):
        if not store.acknowledge(alert_id, cid):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No such open alert for you")
        return {"ok": True}

    # --- thresholds (R10) ------------------------------------------------------
    @app.get("/api/patients/{patient_id}/thresholds", tags=["thresholds"])
    def get_thresholds(patient_id: str = Depends(own_patient)):
        return store.thresholds(patient_id)

    @app.put("/api/patients/{patient_id}/thresholds", tags=["thresholds"])
    def put_thresholds(body: Thresholds, patient_id: str = Depends(own_patient),
                       cid: str = Depends(current_clinician)):
        """T11: changes apply to this patient only, from the next reading on."""
        values = {k: v for k, v in body.model_dump().items() if v is not None}
        merged = store.set_thresholds(patient_id, values, cid)
        log.info("Thresholds for %s changed by %s: %s", patient_id, cid, values)
        return merged

    @app.get("/api/stats", tags=["system"])
    def stats(cid: str = Depends(current_clinician)):
        """Feed statistics (R9 evidence): all patients, counts only, no patient data."""
        c = store.counters()
        return {k: c.get(k, 0) for k in ["received", "duplicates", "sensor_errors", "late", "alerts"]}

    return app


app = create_app()
