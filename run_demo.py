"""
Start the whole system with one command:

    IoT simulator  ->  API (classify, store, alert)  ->  clinician dashboard

    .venv\\Scripts\\python.exe run_demo.py            (Windows)
    .venv/bin/python run_demo.py                     (macOS / Linux)

    API + docs:  http://127.0.0.1:8000/docs
    Dashboard:   http://localhost:8501

Each run starts with an empty database. Use --keep-history to keep earlier runs.
Other options go to the simulator, e.g.  run_demo.py --interval 1 --patients 20
Press Ctrl+C once to stop everything.
"""

import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
PY = sys.executable  # the same Python (the .venv) for every service
DB = ROOT / "data" / "private" / "ipms.db"
API = "http://127.0.0.1:8000"

args = sys.argv[1:]
keep = "--keep-history" in args
sim_args = [a for a in args if a != "--keep-history"] or ["--interval", "2"]

if not keep and DB.exists():
    DB.unlink()
    print("Started a fresh database (use --keep-history to keep earlier runs).")

# A new random sensor key every run: only our simulator can post readings.
env = {**os.environ, "MEDLINK_DEVICE_KEY": secrets.token_urlsafe(16), "MEDLINK_API_URL": API}

procs = []
try:
    print("Starting API on", API)
    procs.append(subprocess.Popen(
        [PY, "-m", "uvicorn", "app.main:app", "--port", "8000", "--log-level", "warning"],
        cwd=ROOT, env=env))
    for _ in range(60):
        try:
            if requests.get(f"{API}/api/health", timeout=1).ok:
                break
        except requests.exceptions.RequestException:
            time.sleep(0.5)
    else:
        sys.exit("The API did not start: see the error above.")

    print("Starting IoT simulator (log: simulator/output/stream_log.jsonl)")
    procs.append(subprocess.Popen(
        [PY, str(ROOT / "simulator" / "iot_simulator.py"), "--api-url", f"{API}/api/vitals", *sim_args],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL))

    print("Starting dashboard: http://localhost:8501   (API docs: http://127.0.0.1:8000/docs)")
    print("Press Ctrl+C to stop everything.\n")
    subprocess.run([PY, "-m", "streamlit", "run", str(ROOT / "dashboard" / "app.py")], cwd=ROOT, env=env)
except KeyboardInterrupt:
    pass
finally:
    for p in reversed(procs):
        p.terminate()
    for p in procs:
        p.wait()
    print("Stopped the simulator, API and dashboard.")
