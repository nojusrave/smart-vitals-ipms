

| Asked for | Where / how |
|---|---|
| One stream per patient, one reading a minute | Every tick (= 1 simulated minute) each patient sends their next row of `data/demo_vitals.csv`, exactly as written, looping after the last row. `--interval 60` runs it in real time; the default of 2 s per tick is for demos. |
| Optional generated values | `--physiology`: a physiology model per patient instead of the CSV: each vital drifts smoothly around the patient's own baseline (median of their Normal rows in `demo_vitals.csv`) with sensor noise. Clinical episodes (infection/early sepsis, respiratory deterioration, hypertensive episode, tachyarrhythmia; hyper-/hypoglycaemia for diabetic patients) build up over minutes and recover, more often for High-risk patients. `--event-rate 3` makes episodes 3x as frequent. Off by default. |
| Five vital signs, glucose only for diabetes | Heart rate, SpO2, blood pressure (systolic/diastolic), temperature, and blood glucose. Glucose is `null` unless `diabetic` is true. |
| Risk group (R1) | Every message carries `risk_group` (Low / Medium / High). |
| Fault mix | `--faults realistic` (default): 2% dropout, 1.5% delayed, 0.3% impossible, 0.7% duplicate. `--faults test`: the heavy mix below, for T7–T10. `--faults none`: clean feed. |
| Dropouts | 10% (test mix): the reading is never sent. Blank CSV cells also arrive as a missing vital (`null`). |
| Delayed readings | 10% (test mix): held back and delivered 2–5 simulated minutes late, out of order, with the original `timestamp`. |
| Impossible values | 5% (test mix): HR 999, SpO2 150%, temperature 10.5 °C, systolic 400 or glucose −5. |
| Duplicate messages | 5% (test mix): sent twice with the same `message_id`, so the API can de-duplicate. |
| Send to the API | HTTP POST to `http://localhost:8000/api/vitals` (`--api-url` to change it). If the API is down, the simulator switches to offline mode and only logs. |
| Evidence for testing | Every message is written to `simulator/output/stream_log.jsonl`, with the injected problem recorded for checking T1 and T7–T10. A summary is printed at the end. |

### Run it

```bash
python simulator/iot_simulator.py                                        # all 60 patients until Ctrl+C
python simulator/iot_simulator.py --patients 10 --minutes 10 --seed 42   # test T1: 100 readings
python simulator/iot_simulator.py --faults test                         # heavy R9 fault mix (T7-T10)
python simulator/iot_simulator.py --interval 60                          # real time
python simulator/iot_simulator.py --no-api                               # don't POST, log only
python simulator/iot_simulator.py --help                                 # all options
```

How it works and its limits are recorded in `data/DATA_CARD.md`.
