"""R3: classify a reading with the saved model, combined with the patient's own
alert thresholds (R10).

The model is the one chosen in notebook 02 (models/model_v2.*): a random forest
that says Critical whenever P(Critical) >= its tuned cut-off, so fewer Critical
readings are missed. If it is missing, the first model from notebook 01 is used.

The final status is the more severe of the model and the thresholds, so a
clinician can make alerts more sensitive for one patient without retraining.
"""

import json
import warnings
from pathlib import Path

import joblib
import pandas as pd

from src.vitals import overall_status, vital_statuses, worst

ROOT = Path(__file__).resolve().parent.parent
MODELS = ["model_v2", "first_model"]  # first one found is used

RISK_LEVEL = {"Low": 1, "Medium": 2, "High": 3}
# API field -> model feature name
FEATURE_MAP = {
    "heart_rate": "heart_rate", "spo2": "spo2", "systolic": "systolic_bp",
    "diastolic": "diastolic_bp", "temperature": "temperature", "blood_glucose": "glucose",
}


class Classifier:
    def __init__(self, models_dir=ROOT / "models"):
        self.model = self.features = self.name = None
        self.cutoff = None
        for name in MODELS:
            path, info_path = Path(models_dir) / f"{name}.joblib", Path(models_dir) / f"{name}.json"
            if path.exists() and info_path.exists():
                info = json.loads(info_path.read_text())
                self.model, self.features, self.name = joblib.load(path), info["features"], name
                self.cutoff = info.get("critical_cutoff")  # None: plain most-likely label
                break

    @property
    def loaded(self):
        return self.model is not None

    def model_status(self, r):
        """Returns (label, P(Critical)) from the model, or (None, None) without one."""
        if not self.loaded:
            return None, None
        row = {"risk_level": RISK_LEVEL.get(r["risk_group"], 2), "diabetic": float(r["diabetic"])}
        for api_col, feat in FEATURE_MAP.items():
            v = r.get(api_col)
            row[feat] = float("nan") if v is None else float(v)
        X = pd.DataFrame([row], columns=self.features).astype(float)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            proba = self.model.predict_proba(X)[0]
        classes = list(self.model.classes_)
        p_crit = float(proba[classes.index("Critical")])
        label = classes[int(proba.argmax())]
        if self.cutoff is not None and p_crit >= self.cutoff:
            label = "Critical"
        return str(label), round(p_crit, 3)

    def classify(self, r, thresholds):
        """Returns (status, per-vital statuses, model status, rule status, P(Critical))."""
        per_vital = vital_statuses(r, thresholds)
        rule = overall_status(per_vital)
        model, p_crit = self.model_status(r)
        status = rule if model is None else worst(model, rule)
        return status, per_vital, model, rule, p_crit
