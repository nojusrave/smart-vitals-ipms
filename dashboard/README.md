# dashboard/ (R5, R8, R10)

The clinician-facing dashboard: log in, see only your own patients, view each patient's vital-sign trends and alerts, and set alert thresholds for a patient.

Your Week 5 charts are the starting point. A Python dashboard framework (for example Streamlit or Dash) talking to your API is a quick route; say in an ADR why you chose yours.

## Running it

The dashboard gets everything from the API (`app/`): sign-in, the clinician's own patients, readings, alerts and thresholds. It refreshes itself every few seconds (sidebar: *Live feed*). From the project folder, one command starts the API, the simulator and the dashboard:

```powershell
.venv\Scripts\python.exe run_demo.py
```

- Dashboard: http://localhost:8501 (sign in as `clinician_01`, passcode `medlink2026` unless `MEDLINK_PASSCODE` is set)
- API docs: http://127.0.0.1:8000/docs

Press Ctrl+C to stop everything. Each run starts with an empty database; add `--keep-history` to keep earlier runs. Use `python -m streamlit`, not `streamlit`: the `streamlit` command is not on the PATH.
