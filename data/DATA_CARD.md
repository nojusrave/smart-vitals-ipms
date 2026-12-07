# Data card: MedLink IPMS simulated vitals

| Item | Details |
|---|---|
| **Type** | Simulated telemetry generated via code (`simulator/iot_simulator.py`) using the synthetic baseline dataset `data/demo_vitals.csv` |
| **Licence** | N/A. Internal synthetic project data set created for the MedLink Community Health Trust IPMS prototype. No real patient data is used. |
| **How readings are made** | One stream per patient: every tick (= 1 simulated minute) each patient sends one reading with 5 vital signs: Heart Rate, SpO2, Blood Pressure (systolic/diastolic), Body Temperature and Blood Glucose (strictly for patients with diabetes; `None` for everyone else). Each patient's stream replays that patient's own 30 baseline rows in order and loops. Real time per tick is configurable (`--interval 60` = one reading a minute in real time; the default 2 s is for demos). |
| **How labels are made** (Normal / Warning / Critical) | Determined using threshold-based clinical safety rules, for example if heart rate goes above 130 beats per minute or SpO2 drops below 88% the reading is tracked as Critical for anyone. In the dashboard the clinician can tune thresholds per patient (R10), so the live alert status is recalculated from the vitals. |
| **How values are streamed** | By default the simulator sends each patient's rows of `demo_vitals.csv` exactly as written, one row per simulated minute, in file order (looping after row 30). Optional, off by default (`--physiology`): a physiology model per patient (`PatientModel` in the simulator): each vital follows a mean-reverting random walk around the patient's own baseline (median of their Normal rows in `demo_vitals.csv`), plus sensor noise and device rounding. Clinical episodes (infection/early sepsis, respiratory deterioration, hypertensive episode, tachyarrhythmia; hyper-/hypoglycaemia for diabetic patients) build up, hold and recover over tens of minutes; High-risk patients have them more often. |
| **Problems built in to test R9** | Default (`--faults realistic`): about 4.5% of readings have a problem (2% dropout, 1.5% delayed, 0.3% impossible, 0.7% duplicate). With `--faults test`, each reading gets one injected problem at random: **dropout** 10% (reading never sent), **delayed** 10% (held back and delivered 2–5 simulated minutes late, out of order, with its original timestamp), **impossible value** 5% (HR 999, SpO2 150%, temperature 10.5 °C, systolic 400 or glucose −5), **duplicate** 5% (same message sent twice with the same `message_id`). 70% of readings are clean. Blank cells in the CSV also arrive as missing vitals (`None`), simulating a single sensor dropping out. |
| **Patients and risk groups** | 60 patients (P001–P060): 32 Low, 16 Medium, 12 High risk, sorted by their conditions (diabetes etc.). 23 patients have diabetes. Every message carries the patient's risk group (R1). |
| **Rows and columns** | `demo_vitals.csv`: 1,800 rows (30 readings × 60 patients), 10 columns: identifiers, risk tier, diabetes flag, vital parameters and status. Each simulator message has 11 fields (see below). |
| **Where it is stored** | Baseline: `data/demo_vitals.csv`. Simulator output: sent by HTTP POST to the API (`http://localhost:8000/api/vitals`, Week 8) and logged to `simulator/output/stream_log.jsonl`. If the API is not running the simulator switches to offline (log-only) mode. |

## Fields: simulator message (what is sent to the API)

| Field | Meaning | Units | Notes |
|---|---|---|---|
| message_id | Unique ID of the reading, `<patient_id>-<sequence>` | String | Same ID on both copies of a duplicate, so the API can ignore the second (idempotency) |
| patient_id | Patient identifier | String | e.g. P001 |
| risk_group | Risk group (R1) | Category | Low, Medium, High |
| diabetic | Whether the patient has diabetes | Boolean | |
| timestamp | UTC time the reading was **taken** (simulated clock) | ISO 8601 | Delayed readings keep their original timestamp, so they arrive out of order |
| heart_rate | Heart rate | BPM | `null` if missing |
| spo2 | Oxygen saturation | % | `null` if missing |
| systolic | Systolic blood pressure | mmHg | `null` if missing |
| diastolic | Diastolic blood pressure | mmHg | `null` if missing |
| temperature | Body temperature | °C | `null` if missing |
| blood_glucose | Blood sugar | mg/dL | `null` for non-diabetic patients |

The log file (`stream_log.jsonl`) wraps each message with `sent_at`, `anomaly` (which problem was injected: ground truth for testing only, never sent to the API), `sent` and `api_status`.

## How to run

```bash
python simulator/iot_simulator.py                                  # all patients, 1 tick every 2 s, until Ctrl+C
python simulator/iot_simulator.py --patients 10 --minutes 10 --seed 42   # test T1
python simulator/iot_simulator.py --interval 60                    # real time: one reading a minute
python simulator/iot_simulator.py --no-api                         # log only, do not POST
```

Example run with the heavy fault mix (`--faults test`, 10 patients × 10 simulated minutes, seed 42): 100 readings generated, 69 clean, 12 dropped, 10 delayed, 2 impossible values, 7 duplicates. 88 unique readings delivered; 107 messages sent including duplicate copies.

## Known limitations

**Synthetic distribution:** the data is generated using baseline statistical ranges and does not capture complex, multi-day longitudinal clinical deterioration trajectories or physiological interactions.

**Pseudo-random anomalies:** dropouts and glitches are simulated via random probability weights rather than mirroring the physical hardware failure rates of specific commercial IoT wearable devices. Only one problem is injected per reading, and a dropped reading is never resent.

**Replayed history:** each patient only has 30 baseline readings, so a stream longer than 30 minutes repeats the same pattern. Readings are replayed, not generated from a physiological model.

**Simulated clock:** timestamps come from a simulated clock (1 tick = 1 minute), not from real device clocks, so clock drift between devices is not simulated.

**Model generalisation:** machine learning models trained on this dataset learn synthetic threshold boundaries rather than nuanced real-world human physiological variation.
