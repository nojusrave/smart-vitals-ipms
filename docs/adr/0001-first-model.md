# ADR 1: My first model, and the baseline it must beat

**Status:** accepted (first model 23 Nov 2026; replaced by model v2 with a tuned cut-off, 30 Nov 2026)
**Date:** 30 Nov 2026

## Context
The model must classify each reading as Normal, Warning or Critical (R3). A missed Critical means no alert (R4); a false Critical is a false alarm (R9). Which mistake matters more for MedLink?

A missed Critical matters more: a patient who is deteriorating gets no help, while a false alarm costs a clinician a minute. False alarms still matter, because too many lead to alarm fatigue, so I set a target of **recall for Critical ≥ 0.90 on unseen patients** and then kept false alarms as low as possible.

The data is `data/demo_vitals.csv`: 1,800 synthetic readings from 60 patients, 12% Critical. Models are always tested on patients they never saw, so the result says how well they work for a new patient.

## Options considered
- A baseline with no learning (always the most common label, Normal)
- A straight-line model (logistic regression)
- A random forest
- Gradient boosting, and a forest with extra clinical features (notebook 02)
- A random forest with a lower cut-off for Critical (say Critical when P(Critical) ≥ 0.3 instead of picking the most likely label)

## Decision
Build on the **random forest**, and use it with a **Critical cut-off of 0.3** (`models/model_v2.joblib`, used by the API in `app/classifier.py`). The final status in the system is the more severe of the model and the patient's own thresholds (R10).

## Evidence
First model, notebook 01 (one split, 12 unseen patients, 360 readings; `docs/results/first_model.md`):

| Measure | Baseline | First model (random forest) |
|---|---|---|
| accuracy | 0.758 | 0.933 |
| balanced accuracy | 0.333 | 0.847 |
| F1 (macro) | 0.288 | 0.837 |
| recall: Critical | 0.000 | 0.814 |

The baseline scores 76% accuracy while missing every Critical reading, which is why accuracy alone is not used. The first model missed 11 Critical readings on the 12 test patients (recall 0.814, below target) with 0.37 false alarms per 100 Normal readings.

Model v2, notebook 02 (5-fold cross-validation by patient, all 60 patients; `docs/results/model_v2.md`):

| Approach | Recall: Critical | Missed Critical (of 210) | False alarms / 100 Normal | F1 (macro) |
|---|---|---|---|---|
| Logistic regression | 0.714 | 60 | 0.14 | 0.656 |
| Random forest | 0.895 | 22 | 0.07 | 0.853 |
| Gradient boosting | 0.857 | 30 | 0.07 | 0.856 |
| **Random forest + cut-off 0.3** | **0.938** | **13** | **0.41** | 0.827 |

Confusion matrices: `docs/results/first_model_confusion_matrix.png`, `docs/results/model_v2_confusion_matrix.png`. Recall for Critical is at least 0.92 in every risk group and for patients with and without diabetes (fairness table in `docs/results/model_v2.md`).

## Consequences
- **Better:** meets the recall target (0.938): 9 fewer missed Critical readings than the plain forest. Copes with missing vitals (imputer in the pipeline, T7). Recall is similar across risk groups and diabetes status.
- **Worse:** about six times as many false alarms as the plain forest (0.41 vs 0.07 per 100 Normal), and many more when combined with the default thresholds (5.09). A forest of 200 trees is harder to explain than a straight line, so the dashboard shows the model's P(Critical) and which vitals broke a threshold for every reading, and the clinician, not the model, decides. At 5.3 MB and about 6 ms per reading it runs on the server, not the wearable (see `docs/approaches.md`). The labels were made by rules, so part of what the model learned may be those rules.
