"""API tests, one per row of docs/test-plan.md where the API is involved.
Run from the project folder with:  pytest
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
NORMAL = dict(heart_rate=72, spo2=97, systolic=118, diastolic=76, temperature=36.8)
CRITICAL = dict(heart_rate=150, spo2=84, systolic=190, diastolic=115, temperature=39.6)


def reading(pid="P001", n=1, minute=None, vitals=NORMAL, **extra):
    return {
        "message_id": f"{pid}-{n:06d}", "patient_id": pid, "risk_group": "High",
        "diabetic": False, "timestamp": (T0 + timedelta(minutes=n if minute is None else minute)).isoformat(),
        **vitals, **extra,
    }


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / "test.db"))


def login(client, cid="clinician_01"):
    r = client.post("/api/login", json={"clinician_id": cid, "passcode": "medlink2026"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_t1_readings_are_stored(client):
    for pid in ["P001", "P002"]:
        for n in range(1, 6):
            assert client.post("/api/vitals", json=reading(pid, n)).json()["stored"]
    h = login(client)
    assert sum(p["readings"] for p in client.get("/api/patients", headers=h).json()) == 10


def test_t3_critical_reading_alerts_assigned_clinician(client):
    res = client.post("/api/vitals", json=reading(vitals=CRITICAL)).json()
    assert res["status"] == "Critical" and res["alert_id"]
    alerts = client.get("/api/alerts", headers=login(client)).json()
    assert len(alerts) == 1
    a = alerts[0]
    assert a["patient_id"] == "P001" and a["clinician_id"] == "clinician_01"
    assert a["vitals"]["heart_rate"] == 150 and a["timestamp"].startswith("2026-12-01T09:01")
    # ...and nobody else gets it
    assert client.get("/api/alerts", headers=login(client, "clinician_02")).json() == []


def test_t4_other_clinicians_patient_is_refused(client):
    client.post("/api/vitals", json=reading("P020"))
    h = login(client, "clinician_01")
    assert client.get("/api/patients/P020/readings", headers=h).status_code == 403
    assert client.get("/api/patients/P001/readings").status_code == 401  # not signed in


def test_wrong_passcode_is_refused(client):
    r = client.post("/api/login", json={"clinician_id": "clinician_01", "passcode": "wrong"})
    assert r.status_code == 401


def test_t5_history_in_time_order(client):
    for n in [3, 1, 2]:
        client.post("/api/vitals", json=reading(n=n))
    rows = client.get("/api/patients/P001/readings", headers=login(client)).json()
    assert [r["message_id"] for r in rows] == ["P001-000001", "P001-000002", "P001-000003"]


def test_t7_missing_vital_no_crash_no_false_alert(client):
    vitals = {**NORMAL, "heart_rate": None, "spo2": None}
    res = client.post("/api/vitals", json=reading(vitals=vitals))
    assert res.status_code == 200 and res.json()["alert_id"] is None


def test_t8_late_reading_ordered_and_not_alerted_twice(client):
    client.post("/api/vitals", json=reading(n=1))
    client.post("/api/vitals", json=reading(n=3))
    late = client.post("/api/vitals", json=reading(n=2, vitals=CRITICAL)).json()
    assert late["late"] and late["alert_id"]
    again = client.post("/api/vitals", json=reading(n=2, vitals=CRITICAL)).json()
    assert again["duplicate"] and again["alert_id"] is None
    h = login(client)
    rows = client.get("/api/patients/P001/readings", headers=h).json()
    assert [r["message_id"][-1] for r in rows] == ["1", "2", "3"]
    assert len(client.get("/api/alerts", headers=h).json()) == 1


def test_t9_impossible_value_is_sensor_error_not_critical(client):
    res = client.post("/api/vitals", json=reading(vitals={**NORMAL, "heart_rate": 999})).json()
    assert res["sensor_error"] == "HR = 999" and res["alert_id"] is None
    row = client.get("/api/patients/P001/readings", headers=login(client)).json()[0]
    assert row["heart_rate"] is None


def test_t10_duplicate_message_one_alert_only(client):
    first = client.post("/api/vitals", json=reading(vitals=CRITICAL)).json()
    second = client.post("/api/vitals", json=reading(vitals=CRITICAL)).json()
    assert first["alert_id"] and second["duplicate"]
    assert len(client.get("/api/alerts", headers=login(client)).json()) == 1


def test_t11_threshold_change_affects_that_patient_only(client):
    h = login(client)
    borderline = {**NORMAL, "heart_rate": 110}
    assert client.post("/api/vitals", json=reading("P001", 1, vitals=borderline)).json()["alert_id"] is None
    assert client.put("/api/patients/P001/thresholds", headers=h, json={"hr_max": 100}).status_code == 200
    assert client.post("/api/vitals", json=reading("P001", 2, vitals=borderline)).json()["alert_id"]
    assert client.post("/api/vitals", json=reading("P002", 2, vitals=borderline)).json()["alert_id"] is None
    # can't change another clinician's patient
    assert client.put("/api/patients/P020/thresholds", headers=h, json={"hr_max": 100}).status_code == 403


def test_device_key_required_when_configured(client, monkeypatch):
    monkeypatch.setenv("MEDLINK_DEVICE_KEY", "s3cret")
    assert client.post("/api/vitals", json=reading()).status_code == 401
    ok = client.post("/api/vitals", json=reading(), headers={"X-Device-Key": "s3cret"})
    assert ok.status_code == 200
