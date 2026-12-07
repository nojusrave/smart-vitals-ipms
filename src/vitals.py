"""Vital-sign rules shared by the API and the dashboard.

- VALID_RANGES / check_ranges : R9, physiologically impossible values are sensor errors
- DEFAULT_THRESHOLDS / vital_statuses : R10, per-patient alert thresholds
"""

VITALS = ["heart_rate", "spo2", "systolic", "diastolic", "temperature", "blood_glucose"]
VITAL_LABELS = {
    "heart_rate": "HR", "spo2": "SpO2", "systolic": "Systolic", "diastolic": "Diastolic",
    "temperature": "Temp", "blood_glucose": "Glucose", "bp": "BP",
}

# No real sensor on a living patient can report values outside these ranges.
VALID_RANGES = {
    "heart_rate": (25, 250),
    "spo2": (50, 100),
    "temperature": (30.0, 44.0),
    "systolic": (50, 260),
    "diastolic": (30, 160),
    "blood_glucose": (20, 600),
}

DEFAULT_THRESHOLDS = {
    "hr_max": 120,
    "spo2_min": 90,
    "temp_max": 38.5,
    "sys_max": 160,
    "sys_min": 90,
    "dia_max": 100,
    "glu_min": 70,
    "glu_max": 180,
}

SEVERITY = {"Normal": 0, "Warning": 1, "Critical": 2}


def _missing(v):
    return v is None or v != v  # None or NaN


def check_ranges(reading):
    """Blank out impossible values. Returns (cleaned copy, list of 'HR = 999' style errors)."""
    clean, errors = dict(reading), []
    for col, (lo, hi) in VALID_RANGES.items():
        v = clean.get(col)
        if not _missing(v) and not (lo <= v <= hi):
            errors.append(f"{VITAL_LABELS[col]} = {v:g}")
            clean[col] = None
    return clean, errors


def vital_statuses(r, t):
    """Status per vital for one reading under thresholds t."""
    def val(col):
        v = r.get(col)
        return None if _missing(v) else v

    out = {}
    hr = val("heart_rate")
    out["heart_rate"] = ("No data" if hr is None else "Critical" if hr > t["hr_max"]
                         else "Warning" if hr > t["hr_max"] - 15 else "Normal")
    sp = val("spo2")
    out["spo2"] = ("No data" if sp is None else "Critical" if sp < t["spo2_min"]
                   else "Warning" if sp < t["spo2_min"] + 2 else "Normal")
    tp = val("temperature")
    out["temperature"] = ("No data" if tp is None else "Critical" if tp > t["temp_max"]
                          else "Warning" if tp > t["temp_max"] - 0.5 else "Normal")
    sy, di = val("systolic"), val("diastolic")
    if sy is None and di is None:
        out["bp"] = "No data"
    elif (sy is not None and (sy > t["sys_max"] or sy < t["sys_min"])) or (di is not None and di > t["dia_max"]):
        out["bp"] = "Critical"
    elif (sy is not None and (sy > t["sys_max"] - 15 or sy < t["sys_min"] + 5)) or (
            di is not None and di > t["dia_max"] - 10):
        out["bp"] = "Warning"
    else:
        out["bp"] = "Normal"
    gl = val("blood_glucose")
    if not r.get("diabetic", False):
        out["blood_glucose"] = "N/A"
    elif gl is None:
        out["blood_glucose"] = "No data"
    elif gl < t["glu_min"] or gl > t["glu_max"]:
        out["blood_glucose"] = "Critical"
    elif gl < t["glu_min"] + 10 or gl > t["glu_max"] - 20:
        out["blood_glucose"] = "Warning"
    else:
        out["blood_glucose"] = "Normal"
    return out


def overall_status(statuses):
    vals = list(statuses.values()) if isinstance(statuses, dict) else list(statuses)
    if "Critical" in vals:
        return "Critical"
    if "Warning" in vals:
        return "Warning"
    return "Normal"


def worst(*statuses):
    return max(statuses, key=lambda s: SEVERITY.get(s, 0))
