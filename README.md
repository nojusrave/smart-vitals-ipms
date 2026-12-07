# Smart Vitals: Intelligent Patient Monitoring System

> A prototype that streams simulated patient vital signs, classifies each reading as Normal, Warning or Critical, alerts the assigned clinician, and shows trends on a clinician dashboard.

**Student:** Nojus Buisas · **Module:** CMS22301 Intelligent Systems and Emerging Technologies · Ravensbourne University London

> **Prototype only.** This is not a medical device and must not be used for real patients. All data is synthetic.

## What it does
MedLink clinicians monitor patients at home or on a ward without sitting at the bedside. Each patient's wearable (simulated) sends heart rate, SpO2, blood pressure, temperature and, for patients with diabetes, blood glucose once a minute. The API classifies every reading with a machine learning model and the patient's own alert thresholds. When a reading is **Critical**, the API raises one alert to that patient's clinician with the patient ID, the vitals and the time the reading was taken. The alert pops up on the clinician's dashboard and stays in the alerts log until acknowledged. Each clinician signs in and sees only their own patients.

## Architecture
![Architecture](docs/architecture.png)

Readings come from the simulator (edge layer), which streams each patient's rows of `data/demo_vitals.csv` by HTTP POST with a sensor key. The model runs centrally in the API (cloud), which validates each reading, handles duplicates, late readings and sensor errors, classifies it, stores it in SQLite and raises alerts. The Streamlit dashboard reads everything from the API with a bearer token. The simulator, API and dashboard run as three Docker containers from one image (`docker-compose.yml`). Edge vs cloud and model choices: [`docs/approaches.md`](docs/approaches.md). Key decisions: [`docs/adr/`](docs/adr/). The diagram is drawn by `docs/make_architecture.py`.

## How the requirements are met
See [`docs/requirements-checklist.md`](docs/requirements-checklist.md): each requirement, where it is implemented, and the test that proves it. Test results: [`docs/test-plan.md`](docs/test-plan.md).

## Data
Synthetic only: 60 patients × 30 readings in `data/demo_vitals.csv`, labelled Normal / Warning / Critical by threshold rules. The simulator streams each patient's rows exactly as written, one a minute, and injects faults (dropouts, delays, impossible values, duplicates) to test R9. Details: [`data/DATA_CARD.md`](data/DATA_CARD.md). The data is fully synthetic no real patient information has been used.

## Model and results
Random forest with a Critical cut-off of 0.3 (`models/model_v2.joblib`), tested by 5-fold cross-validation on patients the model never saw (notebook 02).

| Measure | Baseline (always Normal) | My model | My target |
|---|---|---|---|
| Recall for Critical | 0.000 | **0.938** | ≥ 0.90 |
| F1 (macro) | 0.298 | 0.827 | |
| False alarms per 100 Normal | 0.00 | 0.41 | as low as possible |

Details, all approaches compared and the confusion matrices: [`docs/results/`](docs/results/).

## How to run it
```bash
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt     # macOS/Linux: .venv/bin/python
.venv\Scripts\python.exe -m pytest                              # model + API tests
.venv\Scripts\python.exe run_demo.py                            # simulator -> API -> dashboard
```
Dashboard: http://localhost:8501 (sign in as `clinician_01` to `clinician_04`, passcode `medlink2026` ) · API docs: http://127.0.0.1:8000/docs.

Options for `run_demo.py` (passed to the simulator): `--interval 1` (seconds per simulated minute), `--patients 20`, `--faults test` (30% faulty readings, to show R9 handling), `--faults none`, `--keep-history`.


## Assumptions and limitations
See [`docs/assumptions.md`](docs/assumptions.md) and [`docs/ethics-security-checklist.md`](docs/ethics-security-checklist.md). In short:
- The labels were made by rules, so the model may partly re-learn those rules; it has never seen real patients.
- Each patient has only 30 independent readings, replayed in a loop, so the live trends jump and repeat rather than showing real deterioration.
- The risk group is given in the data, not worked out by the system from the patient's history.
- Plain HTTP, one shared demo passcode and one shared sensor key; no audit log of who viewed a record; no data retention policy.
- Alerts only appear on the dashboard; nothing pages a clinician or escalates an unacknowledged alert.
- With the default thresholds the system raises about 5 false alarms per 100 Normal readings, which could cause alarm fatigue.
- Patients with poor signal or without the skills or means to use a wearable could be left out.



## References
Harvard style: [`docs/report/references.md`](docs/report/references.md).
