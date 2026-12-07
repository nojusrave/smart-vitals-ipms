# Comparing approaches (Output 1, LO1)

The brief asks you to *critically evaluate at least two approaches and justify your choice against the alternatives*. Use evidence: your own measurements first, then published sources (Harvard references).

## Comparison 1: which model?

All quality figures are from notebook 02: 5-fold cross-validation by patient, so every patient is predicted by a model that never saw them (`docs/results/model_v2.md`). Size and speed were measured on the development laptop on 7 Dec 2026 (one reading at a time, average of repeated runs).

| Criterion | Approach A: threshold rules only | Approach B: logistic regression | Approach C: random forest + tuned cut-off (chosen) |
|---|---|---|---|
| Recall for Critical (unseen patients) | 0.890 (23 of 210 missed) | 0.714 (60 missed) | **0.938** (13 missed) |
| F1 (macro) | 0.561 | 0.656 | 0.827 |
| Precision for Critical | 0.590 | 0.802 | 0.807 |
| False alarms per 100 Normal readings | 4.82 | 0.14 | 0.41 |
| Can a clinician see why it decided? | Yes: each vital is compared with a visible limit | Partly: one weight per vital, but the scaled weights are hard for a clinician to read | Not directly: 200 trees. The dashboard shows P(Critical) and which vitals broke a threshold; the most important features are SpO2 (0.25), heart rate (0.20) and systolic BP (0.19) |
| Size and speed (could it run on the edge?) | No model file; about 0.001 ms per reading | 2.5 KB; about 0.5 ms per reading | 5.3 MB; about 6 ms per reading. Fine for a server; heavy for a wearable |

**Decision and justification:** the random forest with a Critical cut-off of 0.3 is the only approach that meets my target of recall for Critical ≥ 0.90 on unseen patients. A missed Critical reading means no alert, which is the most dangerous error for MedLink, so recall comes first. Logistic regression is smaller, faster and has fewer false alarms, but it misses more than a quarter of Critical readings (60 of 210): a straight line cannot separate readings that are dangerous at *both* ends (e.g. blood pressure too low *or* too high). Threshold rules are transparent and nearly as sensitive (0.890), but raise over ten times as many false alarms as the forest (4.82 vs 0.41 per 100 Normal), which risks alarm fatigue.

I did not choose between the model and the rules: the system uses both, and the final status is the more severe of the two. The rules keep every alert explainable and let a clinician tighten limits for one patient (R10); the model catches combinations that no single limit catches (alerts labelled "ML model" in the live run). The cost is more false alarms (5.09 per 100 Normal for the combined system), which is the trade-off to discuss in the report.

**Weaknesses of the evidence:** the labels in `demo_vitals.csv` were made by rules, so the model may partly re-learn those rules, and real patients would behave differently. The forest's speed and size were measured on a laptop, not on wearable hardware.

## Comparison 2: where does the processing happen?

| Criterion | Edge (wearable or phone) | Cloud | Split (my design) |
|---|---|---|---|
| Time from a Critical reading to an alert | Fastest on the device, but the alert still has to reach the clinician over the network | One network hop, then classification. Measured locally: about 25 ms per reading from POST to stored alert (T1 run) | Same as cloud: the edge sends, the server classifies and alerts |
| Works when the network drops (R9) | Can still classify and warn the patient, but cannot reach a clinician | Readings are lost while offline unless the device buffers them | Readings that arrive late keep the time they were taken and are stored in order (T8); duplicates from re-sending are ignored (T10). A dropped reading is not re-sent in the prototype |
| Privacy: what raw data leaves the patient | Only alerts or summaries | Every reading | Every reading, but only pseudonymous IDs and vitals (no name, address or NHS number), and only from a device with the sensor key |
| Battery, cost and carbon | Classifying on every device uses battery; a 5.3 MB forest is heavy for a wearable | One shared server; devices only measure and send | As cloud: the device only measures and sends one small JSON message a minute |
| Ease of updating the model | Hard: every device must be updated | Easy: replace one file on the server | Easy: `models/model_v2.joblib` is copied into the API image; rebuild and restart |

**Decision and justification:** classification, storage and alerting run centrally; the edge only collects and sends. Reasons: (1) the clinician must see one complete record for each patient (R6), which needs a central store; (2) the chosen model (5.3 MB, about 6 ms per reading) suits a server better than a wearable; (3) the model and the thresholds (R10) change in one place, and every new reading uses them immediately (T11). The cost is that a patient who loses signal cannot be alerted until the readings arrive. A real deployment should add a small edge rule set (e.g. very low SpO2) that warns the patient locally when offline, and buffer readings on the device for re-sending: the API already handles late and repeated messages safely.
