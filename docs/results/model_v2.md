# Model v2 results (30 Nov 2026)

Notebook: `notebooks/02_improve_model.ipynb`. Data: `demo_vitals.csv` (simulated, 1800 readings, 60 patients).

**Evaluation:** 5-fold cross-validation by patient: every patient is predicted by a model that never saw them. Notebook 01 used one split of 12 patients; section 1 of notebook 02 shows that one split gives recall for Critical anywhere from 0.857 to 0.944 for the same model, and notebook 01's own split gave 0.814, lower than all five folds.

## All approaches (unseen patients)

| Approach | Recall: Critical | Missed Critical | False alarms / 100 Normal | Precision: Critical | F1 (macro) |
|---|---|---|---|---|---|
| Rules only | 0.890 | 23 | 4.82 | 0.590 | 0.561 |
| Baseline | 0.000 | 210 | 0.00 | 0.000 | 0.298 |
| Logistic regression | 0.714 | 60 | 0.14 | 0.802 | 0.656 |
| Random forest (first model) | 0.895 | 22 | 0.07 | 0.883 | 0.853 |
| Gradient boosting | 0.857 | 30 | 0.07 | 0.887 | 0.856 |
| Forest + clinical features | 0.886 | 24 | 0.07 | 0.894 | 0.866 |
| Random forest + tuned cut-off | 0.938 | 13 | 0.41 | 0.807 | 0.827 |
| Forest + clinical features + tuned cut-off | 0.910 | 19 | 0.83 | 0.793 | 0.827 |
| System: forest + cut-off + default thresholds | 0.948 | 11 | 5.09 | 0.565 | 0.566 |

![Comparison](model_v2_comparison.png)

![Confusion matrices](model_v2_confusion_matrix.png)

## Chosen model
Random forest + Critical cut-off (final cut-off 0.3). Recall for Critical 0.895 -> **0.938** (target 0.90 met); missed Critical 22 -> 13 of 210; false alarms per 100 Normal 0.07 -> 0.41.

## Same 12 test patients as notebook 01

|  | first model | tuned cut-off (0.3) |
|---|---|---|
| recall: Critical | 0.814 | 0.949 |
| precision: Critical | 0.923 | 0.836 |
| F1 (macro) | 0.837 | 0.826 |
| balanced accuracy | 0.847 | 0.820 |
| accuracy | 0.933 | 0.936 |
| missed Critical | 11 | 3 |
| false alarms per 100 Normal | 0.366 | 0.733 |

## Recall for Critical by group (fairness)

| group | patients | Critical readings | first model | chosen model |
|---|---|---|---|---|
| Low risk | 32 | 92 | 0.902 | 0.924 |
| Medium risk | 16 | 56 | 0.893 | 0.946 |
| High risk | 12 | 62 | 0.887 | 0.952 |
| Diabetic | 23 | 83 | 0.880 | 0.952 |
| Not diabetic | 37 | 127 | 0.906 | 0.929 |

