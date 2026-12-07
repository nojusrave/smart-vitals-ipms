"""
MedLink IoT sensor-feed simulator (R2, R9).

One stream per patient: every simulated minute ("tick") each patient's wearable
sends one reading with the five vital signs (glucose only for patients with
diabetes) and the patient's risk group (R1).

Where the numbers come from (default: demo_vitals.csv, exactly as written):
  Each patient's wearable sends that patient's own CSV rows in order, one row
  per simulated minute, looping back to the first row after the last. No values
  are generated or changed (apart from the R9 faults below). The CSV rows are
  independent samples, so values can jump from one minute to the next.

Optional --physiology: generated values instead of the CSV. Each patient starts from their own resting values (the median of their Normal
  rows in demo_vitals.csv). Every minute each vital drifts smoothly around that
  baseline with mean-reverting noise, plus sensor noise and device rounding.
  Now and then a patient has a clinical episode (infection/early sepsis,
  respiratory deterioration, hypertensive episode, tachyarrhythmia, and for
  diabetic patients hyper- or hypoglycaemia) that builds up over minutes, holds
  and recovers, so readings move Normal -> Warning -> Critical -> back, as on a
  real monitor. High-risk patients deteriorate more often.

Problems are injected on purpose so R9 handling can be tested
(--faults realistic: ~4.5% of readings, the default; --faults test: 30%):
  - dropout     : the whole reading is lost (never sent)
  - delayed     : the reading is held back and delivered 2-5 ticks later,
                  out of order, with its ORIGINAL timestamp
  - impossible  : one vital is replaced with a physiologically impossible value
  - duplicate   : the same message (same message_id) is sent twice
Blank cells in the source CSV also come through as missing vitals (None).

Readings are POSTed to the API (Week 8). If the API is not running, the
simulator switches to offline mode and only logs. Every message is also
written to a JSON Lines file so test runs (e.g. T1, T7-T10) can be checked.

Usage examples:
  python simulator/iot_simulator.py                         # all patients, 1 tick every 2 s, until Ctrl+C
  python simulator/iot_simulator.py --patients 10 --minutes 10 --interval 0.2
  python simulator/iot_simulator.py --interval 60           # real time: one reading a minute
  python simulator/iot_simulator.py --no-api --seed 42      # reproducible, log only
  python simulator/iot_simulator.py --faults test           # heavy R9 fault mix for T7-T10
  python simulator/iot_simulator.py --physiology            # generated values instead of the CSV
  python simulator/iot_simulator.py --physiology --event-rate 3   # ... deteriorating 3x as often
"""

import argparse
import csv
import json
import os
import random
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CSV = ROOT / "data" / "demo_vitals.csv"
DEFAULT_OUT = ROOT / "simulator" / "output" / "stream_log.jsonl"

# API endpoint (Week 8 requirement: send readings to your API)
API_URL = "http://127.0.0.1:8000/api/vitals"

RISK_LABELS = {"1": "Low", "2": "Medium", "3": "High"}

# R9 fault mixes (--faults). "realistic" is roughly what a hospital wearable
# network sees; "test" is the heavy mix used to exercise T7-T10 quickly.
FAULT_PROFILES = {
    "realistic": {"normal": 0.955, "dropout": 0.02, "delayed": 0.015, "impossible": 0.003, "duplicate": 0.007},
    "test": {"normal": 0.70, "dropout": 0.10, "delayed": 0.10, "impossible": 0.05, "duplicate": 0.05},
    "none": {"normal": 1.0, "dropout": 0.0, "delayed": 0.0, "impossible": 0.0, "duplicate": 0.0},
}
ANOMALY_WEIGHTS = FAULT_PROFILES["realistic"]  # replaced by --faults at start-up

# Values no real sensor on a living patient could report
IMPOSSIBLE_VALUES = {
    "heart_rate": 999.0,
    "spo2": 150.0,
    "temperature": 10.5,
    "systolic": 400.0,
    "blood_glucose": -5.0,
}

DELAY_TICKS = (2, 5)  # a delayed reading arrives 2-5 simulated minutes late


# ---------------------------------------------------------------------------
# Loading the patient baselines
# ---------------------------------------------------------------------------
def first_present(row, *keys, default=None):
    """Return the first non-empty value among several possible CSV column names."""
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return value
    return default


def to_float(value):
    """Convert a CSV cell to float; blank/invalid cells become None (a missing reading)."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load_patient_streams(csv_path):
    """Group the CSV rows by patient: each patient gets their own ordered stream."""
    path = Path(csv_path)
    if not path.exists():
        print(f"Error: {path} not found.")
        return {}
    streams = defaultdict(list)
    with open(path, mode="r", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            streams[row.get("patient_id", "P_UNKNOWN")].append(row)
    return dict(sorted(streams.items()))


def build_reading(row, patient_id, seq, timestamp, run_tag=""):
    """Turn one CSV row into the message a wearable would send."""
    risk_group = row.get("risk_group") or RISK_LABELS.get(
        str(row.get("risk_level", "")).strip(), "Medium"
    )
    has_diabetes = str(
        first_present(row, "diabetic", "has_diabetes", default="0")
    ).strip().lower() in ("1", "true", "yes")

    reading = {
        "message_id": f"{patient_id}-{run_tag}{seq:06d}",  # unique per reading (and per run): lets the API drop duplicates
        "patient_id": patient_id,
        "risk_group": risk_group,  # R1
        "diabetic": has_diabetes,
        "timestamp": timestamp.isoformat(),  # when the reading was TAKEN
        "heart_rate": to_float(row.get("heart_rate")),
        "spo2": to_float(row.get("spo2")),
        "systolic": to_float(first_present(row, "systolic_bp", "systolic")),
        "diastolic": to_float(first_present(row, "diastolic_bp", "diastolic")),
        "temperature": to_float(row.get("temperature")),
        # Rule: glucose ONLY for patients with diabetes
        "blood_glucose": (
            to_float(first_present(row, "glucose", "blood_glucose")) if has_diabetes else None
        ),
    }
    return reading


# ---------------------------------------------------------------------------
# R9: injected problems
# ---------------------------------------------------------------------------
def pick_anomaly(rng, weights=None):
    weights = weights or ANOMALY_WEIGHTS
    return rng.choices(list(weights), weights=list(weights.values()), k=1)[0]


# ---------------------------------------------------------------------------
# Physiology model: smooth, patient-specific vitals with clinical episodes
# ---------------------------------------------------------------------------
# Each vital drifts around its target with mean-reverting noise (an
# Ornstein-Uhlenbeck process): (pull back to target per minute, noise per minute,
# sensor noise, decimals shown). Temperature changes slowly, heart rate quickly.
DYNAMICS = {
    "heart_rate":    (0.20, 1.8, 1.0, 0),
    "spo2":          (0.35, 0.35, 0.3, 0),
    "systolic":      (0.12, 2.0, 2.0, 0),
    "diastolic":     (0.12, 1.2, 1.5, 0),
    "temperature":   (0.04, 0.02, 0.03, 1),
    "blood_glucose": (0.06, 1.5, 3.0, 0),
}
# Physical limits for a living patient (keeps the model's own state sensible;
# deliberately impossible values only come from the injected R9 faults).
LIMITS = {
    "heart_rate": (35, 200), "spo2": (70, 100), "systolic": (60, 240),
    "diastolic": (35, 140), "temperature": (34.5, 41.5), "blood_glucose": (35, 450),
}
# Fallback baseline if a patient has no Normal rows in the CSV
DEFAULT_BASELINE = {
    "heart_rate": 72, "spo2": 97, "systolic": 128, "diastolic": 82,
    "temperature": 36.8, "blood_glucose": 135,
}

# Clinical deteriorations. "effect" is the change at full severity; it builds up
# over `onset` minutes, holds, then fades over `recover` minutes. Severity varies,
# so some episodes only reach Warning and others become Critical.
EPISODES = {
    "infection / early sepsis": dict(
        effect={"temperature": +1.9, "heart_rate": +30, "systolic": -28, "diastolic": -14, "spo2": -3},
        onset=(20, 45), hold=(20, 60), recover=(30, 60), weight=3),
    "respiratory deterioration": dict(
        effect={"spo2": -10, "heart_rate": +22},
        onset=(5, 15), hold=(5, 20), recover=(10, 25), weight=2),
    "hypertensive episode": dict(
        effect={"systolic": +55, "diastolic": +25, "heart_rate": +8},
        onset=(10, 25), hold=(10, 30), recover=(20, 40), weight=2),
    "tachyarrhythmia": dict(
        effect={"heart_rate": +65},
        onset=(1, 3), hold=(3, 15), recover=(2, 8), weight=1),
    "hyperglycaemia": dict(
        effect={"blood_glucose": +160},
        onset=(30, 60), hold=(20, 60), recover=(40, 90), weight=2, diabetic_only=True),
    "hypoglycaemia": dict(
        effect={"blood_glucose": -80, "heart_rate": +15},
        onset=(10, 20), hold=(5, 15), recover=(10, 20), weight=2, diabetic_only=True),
}
# Chance per simulated minute that a stable patient starts an episode (x --event-rate)
EPISODE_RATE = {"Low": 0.0015, "Medium": 0.003, "High": 0.006}
# Chance that a patient is already part-way through an episode when the run starts
START_IN_EPISODE = {"Low": 0.04, "Medium": 0.08, "High": 0.15}


def _smoothstep(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


class PatientModel:
    """One patient's physiology, advanced one simulated minute per step()."""

    def __init__(self, patient_id, rows, rng, event_rate=1.0):
        self.patient_id = patient_id
        self.rng = rng
        self.event_rate = event_rate
        first = rows[0]
        self.risk_group = first.get("risk_group") or RISK_LABELS.get(
            str(first.get("risk_level", "")).strip(), "Medium")
        self.diabetic = str(first_present(first, "diabetic", "has_diabetes", default="0")
                            ).strip().lower() in ("1", "true", "yes")
        self.baseline = self._baseline_from(rows)
        self.state = dict(self.baseline)
        self.episode = None  # (name, severity, onset, hold, recover, minutes elapsed)
        if rng.random() < START_IN_EPISODE.get(self.risk_group, 0.08):
            self._start_episode(already_running=True)
            offsets = self._offsets()
            for v in self.state:
                self.state[v] += offsets.get(v, 0.0)

    def _baseline_from(self, rows):
        """This patient's own resting values: the median of their Normal CSV readings."""
        cols = {"heart_rate": ("heart_rate",), "spo2": ("spo2",),
                "systolic": ("systolic_bp", "systolic"), "diastolic": ("diastolic_bp", "diastolic"),
                "temperature": ("temperature",), "blood_glucose": ("glucose", "blood_glucose")}
        normal = [r for r in rows if str(r.get("status", "Normal")).strip() == "Normal"] or rows
        base = {}
        for vital, keys in cols.items():
            values = sorted(v for v in (to_float(first_present(r, *keys)) for r in normal) if v is not None)
            base[vital] = values[len(values) // 2] if values else DEFAULT_BASELINE[vital]
        # Keep resting values inside the normal band, so deterioration comes from episodes
        base["spo2"] = min(max(base["spo2"], 95.0), 99.0)
        base["temperature"] = min(max(base["temperature"], 36.3), 37.2)
        base["heart_rate"] = min(max(base["heart_rate"], 55.0), 95.0)
        base["systolic"] = min(max(base["systolic"], 105.0), 140.0)
        base["diastolic"] = min(max(base["diastolic"], 65.0), 88.0)
        base["blood_glucose"] = min(max(base["blood_glucose"], 95.0), 160.0)
        return base

    # --- episodes ---------------------------------------------------------
    def _start_episode(self, already_running=False):
        options = {n: e for n, e in EPISODES.items() if self.diabetic or not e.get("diabetic_only")}
        name = self.rng.choices(list(options), weights=[e["weight"] for e in options.values()], k=1)[0]
        e = options[name]
        onset, hold, recover = (self.rng.randint(*e[k]) for k in ("onset", "hold", "recover"))
        elapsed = self.rng.randint(0, onset + hold) if already_running else 0
        self.episode = [name, self.rng.uniform(0.6, 1.3), onset, hold, recover, elapsed]

    def _offsets(self):
        if not self.episode:
            return {}
        name, severity, onset, hold, recover, t = self.episode
        if t < onset:
            level = _smoothstep(t / onset)
        elif t < onset + hold:
            level = 1.0
        else:
            level = 1.0 - _smoothstep((t - onset - hold) / recover)
        return {v: d * severity * level for v, d in EPISODES[name]["effect"].items()}

    @property
    def episode_name(self):
        return self.episode[0] if self.episode else None

    # --- one simulated minute ---------------------------------------------
    def step(self):
        rng = self.rng
        if self.episode:
            self.episode[5] += 1
            _, _, onset, hold, recover, t = self.episode
            if t > onset + hold + recover:
                self.episode = None
        elif rng.random() < EPISODE_RATE.get(self.risk_group, 0.003) * self.event_rate:
            self._start_episode()

        offsets = self._offsets()
        bp_noise = rng.gauss(0, 1)  # systolic and diastolic move together
        for vital, (theta, sigma, _, _) in DYNAMICS.items():
            target = self.baseline[vital] + offsets.get(vital, 0.0)
            if vital == "systolic":
                noise = bp_noise
            elif vital == "diastolic":
                noise = 0.7 * bp_noise + 0.7 * rng.gauss(0, 1)
            else:
                noise = rng.gauss(0, 1)
            x = self.state[vital] + theta * (target - self.state[vital]) + sigma * noise
            lo, hi = LIMITS[vital]
            self.state[vital] = min(max(x, lo), hi)

    def measure(self):
        """What the wearable reports: true state + sensor noise, rounded like a real device."""
        out = {}
        for vital, (_, _, sensor_sd, decimals) in DYNAMICS.items():
            v = self.state[vital] + self.rng.gauss(0, sensor_sd)
            if vital == "spo2":
                v = min(v, 100.0)
            out[vital] = round(v, decimals) if decimals else float(round(v))
            # Now and then one sensor misses a reading (loose probe, cuff not inflated)
            if self.rng.random() < 0.01:
                out[vital] = None
        if not self.diabetic:
            out["blood_glucose"] = None
        return out


def build_model_reading(model, seq, timestamp, run_tag=""):
    """The message a wearable sends, from the physiology model (same shape as build_reading)."""
    return {
        "message_id": f"{model.patient_id}-{run_tag}{seq:06d}",
        "patient_id": model.patient_id,
        "risk_group": model.risk_group,
        "diabetic": model.diabetic,
        "timestamp": timestamp.isoformat(),
        **model.measure(),
    }


def inject_impossible(reading, rng):
    fields = ["heart_rate", "spo2", "temperature", "systolic"]
    if reading["diabetic"]:
        fields.append("blood_glucose")
    field = rng.choice(fields)
    reading[field] = IMPOSSIBLE_VALUES[field]
    return field


# ---------------------------------------------------------------------------
# Sending
# ---------------------------------------------------------------------------
class Sender:
    """POSTs readings to the API; falls back to offline (log-only) mode if it is down."""

    def __init__(self, api_url, use_api, log_path):
        self.api_url = api_url
        self.online = use_api
        # Sensor authentication (R5): the API checks this key if MEDLINK_DEVICE_KEY is set
        key = os.environ.get("MEDLINK_DEVICE_KEY")
        self.headers = {"X-Device-Key": key} if key else {}
        self.log_path = Path(log_path) if log_path else None
        self._log = None
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log = open(self.log_path, "w", encoding="utf-8")

    def send(self, reading, anomaly, note=""):
        api_status = "offline"
        if self.online:
            try:
                response = requests.post(self.api_url, json=reading, timeout=2, headers=self.headers)
                api_status = str(response.status_code)
            except requests.exceptions.RequestException:
                print(f"  !! API not reachable at {self.api_url}: switching to offline mode (log only).")
                self.online = False

        glucose = reading["blood_glucose"]
        print(
            f"  -> {reading['message_id']} [{reading['risk_group']}] "
            f"HR={fmt(reading['heart_rate'])} SpO2={fmt(reading['spo2'])}% "
            f"BP={fmt(reading['systolic'])}/{fmt(reading['diastolic'])} "
            f"Temp={fmt(reading['temperature'])} "
            f"Glucose={'N/A' if not reading['diabetic'] else fmt(glucose)} "
            f"| {anomaly}{(' ' + note) if note else ''} | API: {api_status}"
        )
        self._write(reading, anomaly, sent=True, api_status=api_status, note=note)

    def record_dropout(self, reading):
        print(f"  xx {reading['message_id']} dropped (simulated signal loss)")
        self._write(reading, "dropout", sent=False, api_status="-", note="")

    def _write(self, reading, anomaly, sent, api_status, note):
        if self._log:
            entry = {
                "sent_at": datetime.now(timezone.utc).isoformat(),
                "anomaly": anomaly,  # ground truth for testing only: NOT part of the payload
                "sent": sent,
                "api_status": api_status,
                "note": note,
                "payload": reading,
            }
            self._log.write(json.dumps(entry) + "\n")
            self._log.flush()

    def close(self):
        if self._log:
            self._log.close()


def fmt(value):
    return "None" if value is None else f"{value:g}"


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------
def run_iot_stream(
    csv_path=DEFAULT_CSV,
    interval_seconds=2.0,
    max_patients=None,
    minutes=None,
    seed=None,
    api_url=API_URL,
    use_api=True,
    out_path=DEFAULT_OUT,
    faults="realistic",
    replay=True,
    event_rate=1.0,
):
    """Every tick (= one simulated minute) each patient sends one reading."""
    global ANOMALY_WEIGHTS
    ANOMALY_WEIGHTS = FAULT_PROFILES[faults]
    rng = random.Random(seed)
    streams = load_patient_streams(csv_path)
    if not streams:
        print("No CSV data found to stream.")
        return Counter()
    if max_patients:
        streams = dict(list(streams.items())[:max_patients])
    # Physiology model per patient (default), or replay the CSV rows as they are
    models = {} if replay else {
        pid: PatientModel(pid, rows, random.Random(rng.random()), event_rate)
        for pid, rows in streams.items()
    }

    print("==================================================")
    print(" Starting MedLink IoT Sensor Feed Simulator")
    print(f" Patients: {len(streams)} | 1 tick = 1 simulated minute = {interval_seconds}s real time")
    print(f" Source: {'CSV replay' if replay else 'physiology model'} | Faults: {faults}"
          f"{'' if replay else f' | Episode rate x{event_rate:g}'}")
    print(f" API: {api_url if use_api else 'disabled (offline)'} | Log: {out_path}")
    print("==================================================")

    sender = Sender(api_url, use_api, out_path)
    sim_start = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    run_tag = datetime.now(timezone.utc).strftime("%H%M%S") + "-"  # new run, new message IDs
    seq = defaultdict(int)
    delayed_queue = []  # (deliver_at_tick, reading, ticks_late)
    stats = Counter()
    tick = 0

    try:
        while minutes is None or tick < minutes:
            sim_time = sim_start + timedelta(minutes=tick)
            print(f"\n[TICK {tick + 1}] simulated time {sim_time:%H:%M} UTC")

            for patient_id, rows in streams.items():
                seq[patient_id] += 1
                if replay:
                    row = rows[(seq[patient_id] - 1) % len(rows)]  # loop each patient's own history
                    reading = build_reading(row, patient_id, seq[patient_id], sim_time, run_tag)
                else:
                    model = models[patient_id]
                    was = model.episode_name
                    model.step()
                    if model.episode_name and model.episode_name != was:
                        print(f"  ** {patient_id} [{model.risk_group}] starting: {model.episode_name}")
                    elif was and not model.episode_name:
                        print(f"  ** {patient_id} recovered from: {was}")
                    reading = build_model_reading(model, seq[patient_id], sim_time, run_tag)
                anomaly = pick_anomaly(rng)
                stats[anomaly] += 1

                if anomaly == "dropout":
                    sender.record_dropout(reading)
                elif anomaly == "delayed":
                    late_by = rng.randint(*DELAY_TICKS)
                    delayed_queue.append((tick + late_by, reading, late_by))
                    print(f"  .. {reading['message_id']} held back, will arrive {late_by} min late")
                elif anomaly == "impossible":
                    field = inject_impossible(reading, rng)
                    sender.send(reading, anomaly, note=f"({field} glitch)")
                elif anomaly == "duplicate":
                    sender.send(reading, anomaly, note="(1st copy)")
                    sender.send(reading, anomaly, note="(2nd copy, same message_id)")
                else:
                    sender.send(reading, anomaly)

            # Deliver any delayed readings that are now due (out of order)
            due = [d for d in delayed_queue if d[0] <= tick]
            delayed_queue = [d for d in delayed_queue if d[0] > tick]
            for _, reading, late_by in due:
                sender.send(reading, "delayed", note=f"(arrived {late_by} min late)")

            tick += 1
            if minutes is None or tick < minutes:
                time.sleep(interval_seconds)

        # Flush anything still waiting so no reading is silently lost at the end
        for _, reading, late_by in delayed_queue:
            sender.send(reading, "delayed", note=f"(arrived late, flushed at end)")

    except KeyboardInterrupt:
        print("\nIoT Simulator stopped by user.")
    finally:
        sender.close()

    total = sum(stats.values())
    print("\n================ Run summary ================")
    print(f" Ticks: {tick} | Readings generated: {total}")
    for name in ANOMALY_WEIGHTS:
        print(f"   {name:<11}{stats[name]:>6}")
    print(f" Message log: {out_path}")
    return stats


def parse_args():
    p = argparse.ArgumentParser(description="MedLink IoT sensor-feed simulator (R2, R9)")
    p.add_argument("--csv", default=str(DEFAULT_CSV), help="baseline vitals CSV")
    p.add_argument("--interval", type=float, default=2.0,
                   help="real seconds per simulated minute (60 = real time)")
    p.add_argument("--patients", type=int, default=None, help="only stream the first N patients")
    p.add_argument("--minutes", type=int, default=None, help="stop after N simulated minutes")
    p.add_argument("--seed", type=int, default=None, help="random seed for a repeatable run")
    p.add_argument("--api-url", default=API_URL, help="API endpoint to POST readings to")
    p.add_argument("--no-api", action="store_true", help="do not POST, log only")
    p.add_argument("--out", default=str(DEFAULT_OUT), help="JSON Lines message log")
    p.add_argument("--faults", choices=list(FAULT_PROFILES), default="realistic",
                   help="R9 fault mix: realistic (~4.5%% of readings), test (30%%, for T7-T10) or none")
    p.add_argument("--physiology", action="store_true",
                   help="generate values with the physiology model instead of streaming the CSV rows")
    p.add_argument("--event-rate", type=float, default=1.0,
                   help="with --physiology: multiply how often patients deteriorate (e.g. 3)")
    return p.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run_iot_stream(
        csv_path=args.csv,
        interval_seconds=args.interval,
        max_patients=args.patients,
        minutes=args.minutes,
        seed=args.seed,
        api_url=args.api_url,
        use_api=not args.no_api,
        out_path=args.out,
        faults=args.faults,
        replay=not args.physiology,
        event_rate=args.event_rate,
    )
