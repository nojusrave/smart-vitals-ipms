"""Run from the project folder with:  pytest
Checks that the saved model loads, answers with one of its labels, and copes with a missing reading (R9)."""
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "models" / "first_model.joblib"
INFO = ROOT / "models" / "first_model.json"


@pytest.fixture(scope="module")
def saved():
    if not MODEL.exists():
        pytest.skip("no saved model yet: run notebooks/01_first_model.ipynb up to Step 8")
    return joblib.load(MODEL), json.loads(INFO.read_text())


def example(info):
    return pd.DataFrame([info["example_row"]], columns=info["features"]).astype(float)


def test_answers_with_a_known_label(saved):
    model, info = saved
    answer = model.predict(example(info))
    assert len(answer) == 1 and answer[0] in info["labels"]


def test_handles_a_missing_reading(saved):
    """R9: a sensor dropout must not crash the model."""
    model, info = saved
    row = example(info)
    row.iloc[0, row.columns.get_loc(info["features"][-1])] = np.nan
    assert model.predict(row)[0] in info["labels"]


# --- Model v2 (notebook 02): random forest + tuned Critical cut-off -------------
V2 = ROOT / "models" / "model_v2.joblib"
V2_INFO = ROOT / "models" / "model_v2.json"


@pytest.fixture(scope="module")
def v2():
    if not V2.exists():
        pytest.skip("no model v2 yet: run notebooks/02_improve_model.ipynb")
    return joblib.load(V2), json.loads(V2_INFO.read_text())


def test_v2_meets_recall_target(v2):
    """The saved evaluation (unseen patients) reaches the 0.90 recall-for-Critical target."""
    _, info = v2
    assert 0 < info["critical_cutoff"] < 0.5
    assert info["cv_scores"]["recall: Critical"] >= 0.90


def test_api_uses_v2_and_its_cutoff(v2):
    from app.classifier import Classifier
    c = Classifier()
    assert c.name == "model_v2" and c.cutoff == v2[1]["critical_cutoff"]
    very_ill = {"risk_group": "High", "diabetic": False, "heart_rate": 150, "spo2": 84,
                "systolic": 85, "diastolic": 50, "temperature": 39.8, "blood_glucose": None}
    label, p_crit = c.model_status(very_ill)
    assert label == "Critical" and p_crit >= c.cutoff


def test_v2_all_vitals_missing_is_not_critical(v2):
    """R9 / T7: a total sensor dropout must not raise a false Critical."""
    from app.classifier import Classifier
    empty = {"risk_group": "Low", "diabetic": False, "heart_rate": None, "spo2": None,
             "systolic": None, "diastolic": None, "temperature": None, "blood_glucose": None}
    assert Classifier().model_status(empty)[0] != "Critical"
