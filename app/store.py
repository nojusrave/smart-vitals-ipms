"""R6: storage of readings, alerts and thresholds (SQLite).

message_id is the PRIMARY KEY of readings and UNIQUE in alerts, so the same
message can never be stored or alerted twice, even if it is sent twice (R9).
"""

import json
import sqlite3
import threading
from datetime import datetime, timezone

from src.vitals import DEFAULT_THRESHOLDS

SCHEMA = """
CREATE TABLE IF NOT EXISTS readings (
    message_id    TEXT PRIMARY KEY,
    patient_id    TEXT NOT NULL,
    risk_group    TEXT,
    diabetic      INTEGER,
    timestamp     TEXT NOT NULL,      -- when the reading was TAKEN (ISO, UTC)
    received_at   TEXT NOT NULL,      -- when the API received it
    heart_rate REAL, spo2 REAL, systolic REAL, diastolic REAL, temperature REAL, blood_glucose REAL,
    sensor_error  TEXT,               -- R9: impossible values found (blanked above)
    late          INTEGER,            -- R9: arrived after a newer reading
    status        TEXT,               -- final: Normal / Warning / Critical
    model_status  TEXT,               -- R3: what the ML model said
    p_critical    REAL,               -- R3: how sure the model was that it is Critical (0-1)
    rule_status   TEXT,               -- R10: what the patient's thresholds said
    vital_status  TEXT                -- JSON: status per vital
);
CREATE INDEX IF NOT EXISTS idx_readings_patient_time ON readings(patient_id, timestamp);

CREATE TABLE IF NOT EXISTS alerts (
    alert_id      TEXT PRIMARY KEY,
    message_id    TEXT UNIQUE NOT NULL REFERENCES readings(message_id),
    patient_id    TEXT NOT NULL,
    clinician_id  TEXT NOT NULL,
    timestamp     TEXT NOT NULL,
    raised_at     TEXT NOT NULL,
    reason        TEXT,
    vitals        TEXT,               -- JSON snapshot of the vitals
    acknowledged_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_alerts_clinician ON alerts(clinician_id, timestamp);

CREATE TABLE IF NOT EXISTS thresholds (
    patient_id TEXT PRIMARY KEY,
    values_json TEXT NOT NULL,
    updated_by TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS counters (name TEXT PRIMARY KEY, value INTEGER NOT NULL);
"""

VITAL_COLS = ["heart_rate", "spo2", "systolic", "diastolic", "temperature", "blood_glucose"]


def now_iso():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path):
        self.path = str(path)
        self.lock = threading.Lock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        # Upgrade a database made by an older version (run_demo.py --keep-history)
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(readings)")}
        if "p_critical" not in cols:
            self.db.execute("ALTER TABLE readings ADD COLUMN p_critical REAL")
        self.db.commit()

    # --- counters (R9 evidence) -------------------------------------------
    def bump(self, name, n=1):
        self.db.execute(
            "INSERT INTO counters(name, value) VALUES(?, ?) "
            "ON CONFLICT(name) DO UPDATE SET value = value + excluded.value", (name, n))

    def counters(self):
        return {r["name"]: r["value"] for r in self.db.execute("SELECT * FROM counters")}

    # --- thresholds (R10) ----------------------------------------------------
    def thresholds(self, patient_id):
        row = self.db.execute("SELECT values_json FROM thresholds WHERE patient_id = ?",
                              (patient_id,)).fetchone()
        return {**DEFAULT_THRESHOLDS, **(json.loads(row["values_json"]) if row else {})}

    def set_thresholds(self, patient_id, values, clinician_id):
        merged = {**self.thresholds(patient_id), **values}
        with self.lock:
            self.db.execute(
                "INSERT INTO thresholds VALUES(?, ?, ?, ?) ON CONFLICT(patient_id) DO UPDATE SET "
                "values_json = excluded.values_json, updated_by = excluded.updated_by, "
                "updated_at = excluded.updated_at",
                (patient_id, json.dumps(merged), clinician_id, now_iso()))
            self.db.commit()
        return merged

    # --- readings ------------------------------------------------------------
    def has_message(self, message_id):
        return self.db.execute("SELECT 1 FROM readings WHERE message_id = ?",
                               (message_id,)).fetchone() is not None

    def newest_timestamp(self, patient_id):
        row = self.db.execute("SELECT MAX(timestamp) AS t FROM readings WHERE patient_id = ?",
                              (patient_id,)).fetchone()
        return row["t"]

    def insert_reading(self, r):
        cols = ["message_id", "patient_id", "risk_group", "diabetic", "timestamp", "received_at",
                *VITAL_COLS, "sensor_error", "late", "status", "model_status", "p_critical", "rule_status",
                "vital_status"]
        self.db.execute(
            f"INSERT INTO readings({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
            [r[c] for c in cols])

    def insert_alert(self, a):
        cols = ["alert_id", "message_id", "patient_id", "clinician_id", "timestamp", "raised_at",
                "reason", "vitals"]
        self.db.execute(
            f"INSERT OR IGNORE INTO alerts({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
            [a[c] for c in cols])

    def readings(self, patient_id, limit=None):
        q = "SELECT * FROM readings WHERE patient_id = ? ORDER BY timestamp"
        rows = self.db.execute(q, (patient_id,)).fetchall()
        rows = rows[-limit:] if limit else rows
        return [self._reading(r) for r in rows]

    @staticmethod
    def _reading(r):
        d = dict(r)
        d["diabetic"] = bool(d["diabetic"])
        d["late"] = bool(d["late"])
        d["vital_status"] = json.loads(d["vital_status"]) if d["vital_status"] else {}
        return d

    def caseload(self, patient_ids):
        """Latest reading (by time taken) and counts for each patient that has data."""
        out = []
        for pid in patient_ids:
            latest = self.db.execute(
                "SELECT * FROM readings WHERE patient_id = ? ORDER BY timestamp DESC LIMIT 1",
                (pid,)).fetchone()
            if latest is None:
                continue
            n = self.db.execute("SELECT COUNT(*) FROM readings WHERE patient_id = ?", (pid,)).fetchone()[0]
            n_alerts = self.db.execute("SELECT COUNT(*) FROM alerts WHERE patient_id = ?", (pid,)).fetchone()[0]
            out.append({
                "patient_id": pid, "risk_group": latest["risk_group"],
                "diabetic": bool(latest["diabetic"]), "status": latest["status"],
                "last_reading_at": latest["timestamp"], "readings": n, "alerts": n_alerts,
            })
        return out

    # --- alerts ----------------------------------------------------------------
    def alerts(self, clinician_id=None, patient_id=None):
        q, args = "SELECT * FROM alerts WHERE 1=1", []
        if clinician_id:
            q += " AND clinician_id = ?"
            args.append(clinician_id)
        if patient_id:
            q += " AND patient_id = ?"
            args.append(patient_id)
        q += " ORDER BY timestamp DESC, patient_id"
        return [{**dict(r), "vitals": json.loads(r["vitals"])} for r in self.db.execute(q, args)]

    def acknowledge(self, alert_id, clinician_id):
        with self.lock:
            cur = self.db.execute(
                "UPDATE alerts SET acknowledged_at = ? WHERE alert_id = ? AND clinician_id = ? "
                "AND acknowledged_at IS NULL", (now_iso(), alert_id, clinician_id))
            self.db.commit()
            return cur.rowcount
