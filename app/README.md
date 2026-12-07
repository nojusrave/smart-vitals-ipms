# app/ (R3, R4, R5, R6, R9, R10, R11)

The MedLink API (FastAPI). It receives each reading from the sensor feed, checks it, classifies it, stores it, and raises an alert to the assigned clinician when it is Critical.

```
simulator --POST /api/vitals--> API --> SQLite (data/private/ipms.db, git-ignored)
                                 |
dashboard <--Bearer token--------+   only the signed-in clinician's patients
```

| File | What it does |
|---|---|
| `main.py` | The endpoints, and the ingestion steps below |
| `classifier.py` | R3: the saved model from notebook 01 (`models/first_model.joblib`) plus the patient's thresholds (R10). Final status = the more severe of the two |
| `store.py` | R6: readings, alerts, thresholds and feed counters in SQLite |
| `auth.py` | R5: clinician accounts, sign-in tokens, who may see which patient, sensor key |

## What happens to each reading (`POST /api/vitals`)
1. **Sensor check:** if `MEDLINK_DEVICE_KEY` is set, the `X-Device-Key` header must match (401 otherwise).
2. **Duplicate (R9, T10):** a `message_id` already stored is accepted but ignored, so no second alert.
3. **Impossible values (R9, T9):** e.g. HR 999 is recorded as a sensor error, blanked, and can never cause an alert.
4. **Late (R9, T8):** stored by the time it was *taken*; flagged `late` if a newer reading was already stored.
5. **Classify (R3, R10):** the ML model and the patient's thresholds; missing vitals are filled by the model's imputer (T7).
6. **Store (R6)** and, if Critical, **alert (R4)**: one alert (`A-<message_id>`) to the patient's clinician with the patient ID, the vitals and the timestamp.

## Endpoints
Full, clickable list at **http://127.0.0.1:8000/docs** while the API runs.

| Method | Path | Who | |
|---|---|---|---|
| POST | `/api/vitals` | sensor | send one reading |
| POST | `/api/login` | clinician | `{"clinician_id", "passcode"}` → token |
| GET | `/api/patients` | clinician | own caseload with latest status |
| GET | `/api/patients/{id}/readings` | clinician | history in time order (403 if not your patient) |
| GET | `/api/patients/{id}/alerts` | clinician | that patient's alerts |
| GET | `/api/alerts` | clinician | all alerts sent to you |
| POST | `/api/alerts/{id}/acknowledge` | clinician | mark an alert as seen |
| GET/PUT | `/api/patients/{id}/thresholds` | clinician | R10 per-patient thresholds |
| GET | `/api/stats`, `/api/health` | | feed counters, health check |

## Running
`run_demo.py` in the project folder starts the API, the simulator and the dashboard together. On its own:

```bash
python -m uvicorn app.main:app --port 8000
```

Settings (environment or `.env`, see `.env.example`): `MEDLINK_PASSCODE` (demo default `medlink2026`), `MEDLINK_DEVICE_KEY` (unset = open ingestion), `MEDLINK_DB` (database path).

Tests: `tests/test_api.py`, one per test-plan row (T1, T3, T4, T5, T7 to T11). Run `pytest`.
