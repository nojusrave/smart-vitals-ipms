"""MedLink clinician dashboard (R5, R8, R10).

Everything comes from the API (app/main.py): sign-in, the clinician's own
patients, their readings, alerts and thresholds. The dashboard never touches
the data files itself.

    streamlit run dashboard/app.py        (the API must be running: see run_demo.py)
"""

import os

import altair as alt
import pandas as pd
import requests
import streamlit as st

API_URL = os.environ.get("MEDLINK_API_URL", "http://127.0.0.1:8000").rstrip("/")

st.set_page_config(
    page_title="MedLink IPMS — Clinician Dashboard",
    page_icon="🏥",
    layout="wide",
)

# ---------------------------------------------------------------------------
# Styling
# ---------------------------------------------------------------------------
STATUS_COLORS = {
    "Critical": "#d64545",
    "Warning": "#e0a100",
    "Normal": "#2e9e6a",
    "No data": "#8a94a6",
    "N/A": "#8a94a6",
}

st.markdown(
    """
    <style>
    .block-container { padding-top: 2rem; padding-bottom: 2rem; }
    h1, h2, h3 { letter-spacing: -0.01em; }
    .ml-header {
        background: linear-gradient(135deg, #0f4c81 0%, #1b6fb5 100%);
        color: #fff; border-radius: 14px; padding: 1.1rem 1.5rem; margin-bottom: 1.2rem;
    }
    .ml-header h1 { color: #fff; font-size: 1.6rem; margin: 0; padding: 0; }
    .ml-header p { color: #dbe8f6; margin: .25rem 0 0 0; font-size: .92rem; }
    .ml-badge {
        display: inline-block; padding: .15rem .6rem; border-radius: 999px;
        font-size: .78rem; font-weight: 600; color: #fff;
    }
    .ml-patient-card {
        border: 1px solid rgba(128,128,128,.25); border-radius: 12px;
        padding: .9rem 1.1rem; margin-bottom: 1rem;
    }
    .ml-patient-card .pid { font-size: 1.35rem; font-weight: 700; }
    .ml-patient-card .meta { opacity: .75; font-size: .9rem; }
    .ml-vital-status { font-size: .75rem; font-weight: 600; margin-bottom: -.4rem; }
    div[data-testid="stMetric"] { border-radius: 12px; }
    .ml-login-title { text-align: center; margin-bottom: .2rem; }
    .ml-login-sub { text-align: center; opacity: .7; margin-bottom: 1.2rem; }
    </style>
    """,
    unsafe_allow_html=True,
)


def badge(status: str) -> str:
    color = STATUS_COLORS.get(status, STATUS_COLORS["No data"])
    return f'<span class="ml-badge" style="background:{color}">{status}</span>'


# ---------------------------------------------------------------------------
# API client
# ---------------------------------------------------------------------------
class ApiDown(Exception):
    pass


def api(method, path, **kwargs):
    headers = {}
    if st.session_state.get("token"):
        headers["Authorization"] = f"Bearer {st.session_state.token}"
    try:
        r = requests.request(method, f"{API_URL}{path}", headers=headers, timeout=5, **kwargs)
    except requests.exceptions.RequestException as e:
        raise ApiDown(str(e)) from e
    if r.status_code == 401 and path != "/api/login":
        # Token expired or the API restarted: sign in again
        st.session_state.token = None
        st.rerun()
    return r


def schedule_refresh():
    """Re-run the page every few seconds so newly streamed readings appear.

    Uses a timed fragment instead of time.sleep(): a sleeping script can't be
    interrupted, so clicks (e.g. picking another patient) would have to wait.
    The fragment runs once with the page (just arming itself), then again after
    `refresh_s` seconds, when it re-runs the whole page.
    """
    if not st.session_state.get("live", True):
        return
    st.session_state._refresh_armed = False

    @st.fragment(run_every=st.session_state.get("refresh_s", 3))
    def _auto_refresh():
        if st.session_state.get("_refresh_armed"):
            st.rerun(scope="app")
        st.session_state._refresh_armed = True

    _auto_refresh()


def api_down_message(err):
    st.error(
        f"📡 **The MedLink API is not reachable** at `{API_URL}`.\n\n"
        "Start everything from the project folder with:\n\n"
        "`.venv\\Scripts\\python.exe run_demo.py`"
    )
    st.caption(f"Details: {err}")


# ---------------------------------------------------------------------------
# R5: sign-in (checked by the API)
# ---------------------------------------------------------------------------
st.session_state.setdefault("token", None)

if not st.session_state.token:
    _, mid, _ = st.columns([1, 1.2, 1])
    with mid:
        st.markdown("<h1 class='ml-login-title'>🏥 MedLink IPMS</h1>", unsafe_allow_html=True)
        st.markdown(
            "<p class='ml-login-sub'>Clinician sign-in · you will only see your assigned patients</p>",
            unsafe_allow_html=True,
        )
        with st.form("login_form", border=True):
            username = st.text_input("Clinician ID", value="clinician_01")
            password = st.text_input("Passcode", type="password")
            st.caption("Demo accounts clinician_01 to clinician_04. Passcode: medlink2026")
            if st.form_submit_button("Sign in", type="primary", width="stretch"):
                try:
                    r = api("POST", "/api/login", json={"clinician_id": username, "passcode": password})
                except ApiDown as e:
                    api_down_message(e)
                    st.stop()
                if r.status_code == 200:
                    me = r.json()
                    st.session_state.token = me["token"]
                    st.session_state.me = me
                    st.session_state.seen_alerts = None
                    st.rerun()
                else:
                    st.error("Invalid clinician ID or passcode.")
    st.stop()

me = st.session_state.me
assigned_ids = me["patients"]

with st.sidebar:
    st.markdown(f"### 👩‍⚕️ {me['name']}")
    st.caption(f"`{me['clinician_id']}` · {len(assigned_ids)} assigned patients")
    if st.button("Log out", icon=":material/logout:", width="stretch"):
        try:
            api("POST", "/api/logout")
        except ApiDown:
            pass
        st.session_state.token = None
        st.rerun()
    st.divider()
    st.markdown("#### 📡 Live feed (R2)")
    st.toggle("Live updates", value=True, key="live")
    st.slider("Refresh every (s)", 1, 15, 3, key="refresh_s", disabled=not st.session_state.live)
    st.selectbox("Trend window", ["Last 30 min", "Last 1 h", "Last 4 h", "Whole stay"], index=1,
                 key="trend_window", help="How much of the patient's history the trend charts show. "
                                          "Times are when readings were taken (simulated clock).")

# ---------------------------------------------------------------------------
# Data from the API
# ---------------------------------------------------------------------------
try:
    caseload_list = api("GET", "/api/patients").json()
    alerts_list = api("GET", "/api/alerts").json()
    stats = api("GET", "/api/stats").json()
except ApiDown as e:
    api_down_message(e)
    schedule_refresh()
    st.stop()

with st.sidebar:
    st.caption(
        f"Feed: {stats['received']} messages received · {stats['duplicates']} duplicates ignored · "
        f"{stats['sensor_errors']} sensor errors · {stats['late']} late readings re-ordered (R9)"
    )

if not caseload_list:
    st.info(
        "📡 **Waiting for readings.** None of your patients has sent a reading yet. "
        "Make sure the simulator is running (`run_demo.py` starts it). This page refreshes by itself."
    )
    schedule_refresh()
    st.stop()

caseload = pd.DataFrame(caseload_list)

alerts = pd.DataFrame(alerts_list, columns=[
    "alert_id", "message_id", "patient_id", "clinician_id", "timestamp", "raised_at", "reason",
    "vitals", "acknowledged_at",
])
alerts["timestamp"] = pd.to_datetime(alerts["timestamp"], utc=True)


def vitals_text(v, diabetic=True):
    def f(col, fmt="{:.0f}"):
        x = v.get(col)
        return "—" if x is None else fmt.format(x)
    txt = (f"HR {f('heart_rate')} · SpO2 {f('spo2', '{:.1f}')}% · BP {f('systolic')}/{f('diastolic')} · "
           f"Temp {f('temperature', '{:.1f}')}°C")
    if v.get("blood_glucose") is not None:
        txt += f" · Glucose {f('blood_glucose')}"
    return txt


alerts["vitals_text"] = alerts["vitals"].apply(lambda v: vitals_text(v) if isinstance(v, dict) else "")
risk_for = dict(zip(caseload["patient_id"], caseload["risk_group"]))
alerts["risk_group"] = alerts["patient_id"].map(risk_for)

# Pop-up for alerts the API raised since the last refresh (R4)
seen = st.session_state.get("seen_alerts")
if seen is not None:
    for a in alerts[~alerts["alert_id"].isin(seen)].head(5).itertuples():
        st.toast(f"**Critical: {a.patient_id}** ({a.reason})  \n{a.vitals_text}", icon="🚨")
st.session_state.seen_alerts = set(alerts["alert_id"])

# ---------------------------------------------------------------------------
# Sidebar: patient picker and thresholds (R10)
# ---------------------------------------------------------------------------
status_icon = {"Critical": "🔴", "Warning": "🟡", "Normal": "🟢"}
with st.sidebar:
    st.divider()
    st.markdown("#### My patients (R5)")
    label_for = {
        r.patient_id: f"{status_icon.get(r.status, '⚪')} {r.patient_id} · {r.risk_group} risk"
        for r in caseload.itertuples()
    }
    available_patients = sorted(caseload["patient_id"])
    # Remember the choice in a plain session value ("chosen_patient"). Streamlit
    # may discard a widget's own state between runs (e.g. on the auto-refresh,
    # which reruns the page from a fragment), which used to jump back to the first
    # patient. Plain values are never discarded, so restore the widget from it.
    chosen = st.session_state.get("chosen_patient")
    if chosen not in available_patients:
        chosen = available_patients[0]
    st.session_state.chosen_patient = chosen
    st.session_state.selected_patient = chosen

    def _remember_patient():
        st.session_state.chosen_patient = st.session_state.selected_patient

    selected_patient = st.selectbox(
        "Select patient", available_patients, key="selected_patient",
        format_func=lambda p: label_for.get(p, p), on_change=_remember_patient,
    )
    sp = selected_patient
    is_diabetic = bool(caseload.loc[caseload["patient_id"] == sp, "diabetic"].iloc[0])

    st.divider()
    st.markdown(f"#### Alert thresholds — {sp} (R10)")
    saved = api("GET", f"/api/patients/{sp}/thresholds").json()
    t = dict(saved)
    with st.expander("❤️ Heart rate & SpO₂", expanded=True):
        t["hr_max"] = st.slider("Max heart rate (bpm)", 80, 170, int(saved["hr_max"]), key=f"hr_{sp}")
        t["spo2_min"] = st.slider("Min SpO₂ (%)", 75, 97, int(saved["spo2_min"]), key=f"spo2_{sp}")
    with st.expander("🩸 Blood pressure"):
        t["sys_min"], t["sys_max"] = st.slider(
            "Systolic range (mmHg)", 60, 220, (int(saved["sys_min"]), int(saved["sys_max"])), key=f"sys_{sp}")
        t["dia_max"] = st.slider("Max diastolic (mmHg)", 70, 130, int(saved["dia_max"]), key=f"dia_{sp}")
    with st.expander("🌡️ Temperature"):
        t["temp_max"] = st.slider("Max temperature (°C)", 37.2, 41.0, float(saved["temp_max"]),
                                  step=0.1, key=f"temp_{sp}")
    if is_diabetic:
        with st.expander("🍬 Blood glucose"):
            t["glu_min"], t["glu_max"] = st.slider(
                "Glucose range (mg/dL)", 40, 400, (int(saved["glu_min"]), int(saved["glu_max"])), key=f"glu_{sp}")
    changed = {k: v for k, v in t.items() if abs(float(v) - float(saved[k])) > 1e-9}
    if changed:
        r = api("PUT", f"/api/patients/{sp}/thresholds", json=changed)
        if r.ok:
            st.toast(f"Thresholds for {sp} saved: they apply from the next reading.", icon="✅")
        else:
            st.error(f"Thresholds not saved: {r.json().get('detail')}")
    st.caption("Saved in the API. New readings for this patient are checked against them; "
               "other patients are not affected.")

# ---------------------------------------------------------------------------
# Selected patient's history (R6)
# ---------------------------------------------------------------------------
patient_df = pd.DataFrame(api("GET", f"/api/patients/{sp}/readings").json())
patient_df["timestamp"] = pd.to_datetime(patient_df["timestamp"], utc=True)
patient_df["reading"] = range(1, len(patient_df) + 1)

# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------
st.markdown(
    f"""
    <div class="ml-header">
        <h1>🏥 MedLink Clinician Dashboard</h1>
        <p>Remote patient monitoring · {me['name']} · {len(caseload)} patients on caseload</p>
    </div>
    """,
    unsafe_allow_html=True,
)

open_alerts = alerts[alerts["acknowledged_at"].isna()]
s1, s2, s3, s4, s5 = st.columns(5)
s1.metric("Patients", len(caseload), border=True)
s2.metric("🔴 Critical now", int((caseload["status"] == "Critical").sum()), border=True)
s3.metric("🟡 Warning now", int((caseload["status"] == "Warning").sum()), border=True)
s4.metric("🟢 Stable", int((caseload["status"] == "Normal").sum()), border=True)
s5.metric("🚨 Open alerts", len(open_alerts), border=True)

# ---------------------------------------------------------------------------
# Selected patient
# ---------------------------------------------------------------------------
risk_tier = patient_df["risk_group"].iloc[-1]
latest = patient_df.iloc[-1]
current_status = latest["status"]
latest_status = latest["vital_status"]

st.markdown(
    f"""
    <div class="ml-patient-card">
        <span class="pid">{sp}</span> &nbsp; {badge(current_status)}
        <div class="meta">Risk group (R1): <b>{risk_tier}</b> ·
        {'Diabetic — glucose monitored' if is_diabetic else 'Non-diabetic'} ·
        {len(patient_df)} readings · {int((alerts['patient_id'] == sp).sum())} alerts raised</div>
    </div>
    """,
    unsafe_allow_html=True,
)

if current_status == "Critical":
    st.error(f"🚨 Latest reading for **{sp}** is **Critical** — review immediately.")
elif current_status == "Warning":
    st.warning(f"⚠️ Latest reading for **{sp}** is approaching a threshold.")


def last_valid(col):
    s = patient_df[col].dropna()
    if s.empty:
        return None, None
    return s.iloc[-1], (s.iloc[-2] if len(s) > 1 else None)


def spark(col):
    return patient_df[col].dropna().tail(20).tolist() or None


def vital_card(container, label, col, unit, status_key, fmt="{:.0f}"):
    cur, prev = last_valid(col)
    status = latest_status.get(status_key, "No data")
    with container:
        st.markdown(f"<div class='ml-vital-status'>{badge(status)}</div>", unsafe_allow_html=True)
        if cur is None:
            st.metric(label, "—", border=True)
            return
        st.metric(
            label, f"{fmt.format(cur)} {unit}",
            delta=None if prev is None else fmt.format(cur - prev),
            delta_color="off", chart_data=spark(col), border=True,
        )


c1, c2, c3, c4, c5 = st.columns(5)
vital_card(c1, "Heart rate", "heart_rate", "bpm", "heart_rate")
vital_card(c2, "SpO₂", "spo2", "%", "spo2", fmt="{:.1f}")

sys_v, sys_prev = last_valid("systolic")
dia_v, _ = last_valid("diastolic")
with c3:
    st.markdown(f"<div class='ml-vital-status'>{badge(latest_status.get('bp', 'No data'))}</div>",
                unsafe_allow_html=True)
    if sys_v is None and dia_v is None:
        st.metric("Blood pressure", "—", border=True)
    else:
        sys_txt = "—" if sys_v is None else f"{sys_v:.0f}"
        dia_txt = "—" if dia_v is None else f"{dia_v:.0f}"
        st.metric(
            "Blood pressure", f"{sys_txt}/{dia_txt} mmHg",
            delta=None if (sys_v is None or sys_prev is None) else f"{sys_v - sys_prev:.0f} sys",
            delta_color="off", chart_data=spark("systolic"), border=True,
        )

vital_card(c4, "Temperature", "temperature", "°C", "temperature", fmt="{:.1f}")

if is_diabetic:
    vital_card(c5, "Blood glucose", "blood_glucose", "mg/dL", "blood_glucose")
else:
    with c5:
        st.markdown(f"<div class='ml-vital-status'>{badge('N/A')}</div>", unsafe_allow_html=True)
        st.metric("Blood glucose", "N/A", help="Glucose is only monitored for diabetic patients.", border=True)
        st.caption("Not monitored (non-diabetic)")

st.write("")


# ---------------------------------------------------------------------------
# Trends (R8)
# ---------------------------------------------------------------------------
TREND_MINUTES = {"Last 30 min": 30, "Last 1 h": 60, "Last 4 h": 240, "Whole stay": None}


def trend_window(df):
    minutes = TREND_MINUTES.get(st.session_state.get("trend_window"), 60)
    if minutes is None or df.empty:
        return df
    return df[df["timestamp"] >= df["timestamp"].max() - pd.Timedelta(minutes=minutes)]


def trend_chart(cols, labels, title, unit, lines=()):
    window = trend_window(patient_df)
    data = window[["timestamp"] + cols].melt("timestamp", var_name="series", value_name="value").dropna()
    if data.empty:
        st.info(f"No {title.lower()} data recorded.")
        return
    data["series"] = data["series"].map(dict(zip(cols, labels)))
    # Dots only while there are few readings; a long trace reads better as a plain line
    point = alt.OverlayMarkDef(size=18) if len(window) <= 60 else False
    base = alt.Chart(data).mark_line(point=point, strokeWidth=2, interpolate="monotone").encode(
        x=alt.X("timestamp:T", title="Time taken (UTC)", axis=alt.Axis(format="%H:%M")),
        y=alt.Y("value:Q", title=unit, scale=alt.Scale(zero=False)),
        color=alt.Color("series:N", title=None, legend=alt.Legend(orient="top") if len(cols) > 1 else None),
        tooltip=[alt.Tooltip("timestamp:T", title="Taken", format="%H:%M"), "series:N",
                 alt.Tooltip("value:Q", format=".1f")],
    )
    layers = [base]
    for value, label in lines:
        rule_df = pd.DataFrame({"y": [value], "label": [label]})
        layers.append(
            alt.Chart(rule_df).mark_rule(color="#d64545", strokeDash=[6, 4]).encode(
                y="y:Q", tooltip=["label:N", "y:Q"]))
    st.altair_chart(alt.layer(*layers).properties(title=title, height=240), width="stretch")


status_emoji = {"Critical": "🔴 Critical", "Warning": "🟡 Warning", "Normal": "🟢 Normal"}
tab_trends, tab_log, tab_alerts, tab_caseload = st.tabs(
    ["📈 Trends", "📋 Patient history (R6)", f"🚨 Alerts log (R4) · {len(open_alerts)} open",
     "👥 Caseload overview"]
)

with tab_trends:
    r1a, r1b = st.columns(2)
    with r1a:
        trend_chart(["heart_rate"], ["Heart rate"], "Heart rate", "bpm", lines=[(t["hr_max"], "Max HR")])
    with r1b:
        trend_chart(["spo2"], ["SpO₂"], "SpO₂", "%", lines=[(t["spo2_min"], "Min SpO₂")])
    r2a, r2b = st.columns(2)
    with r2a:
        trend_chart(["systolic", "diastolic"], ["Systolic", "Diastolic"], "Blood pressure", "mmHg",
                    lines=[(t["sys_max"], "Max systolic"), (t["sys_min"], "Min systolic"),
                           (t["dia_max"], "Max diastolic")])
    with r2b:
        trend_chart(["temperature"], ["Temperature"], "Temperature", "°C", lines=[(t["temp_max"], "Max temp")])
    if is_diabetic:
        trend_chart(["blood_glucose"], ["Glucose"], "Blood glucose", "mg/dL",
                    lines=[(t["glu_min"], "Min glucose"), (t["glu_max"], "Max glucose")])

with tab_log:
    only_alerts = st.toggle("Show only Warning / Critical readings", value=False)
    log = patient_df.copy()
    if only_alerts:
        log = log[log["status"] != "Normal"]
    log["bp"] = log.apply(
        lambda r: "—" if pd.isna(r["systolic"]) and pd.isna(r["diastolic"])
        else f"{'—' if pd.isna(r['systolic']) else int(r['systolic'])}/"
             f"{'—' if pd.isna(r['diastolic']) else int(r['diastolic'])}",
        axis=1,
    )
    log["status"] = log["status"].map(status_emoji).fillna(log["status"])
    log["late"] = log["late"].map({True: "⏱ late", False: ""})
    cols = ["reading", "timestamp", "heart_rate", "spo2", "bp", "temperature"]
    if is_diabetic:
        cols.append("blood_glucose")
    cols += ["status", "model_status", "p_critical", "sensor_error", "late"]
    st.dataframe(
        log[cols].iloc[::-1], hide_index=True, width="stretch", height=420,
        column_config={
            "reading": st.column_config.NumberColumn("Reading #", width="small"),
            "timestamp": st.column_config.DatetimeColumn("Taken (UTC)", format="HH:mm"),
            "heart_rate": st.column_config.NumberColumn("HR (bpm)", format="%.0f"),
            "spo2": st.column_config.NumberColumn("SpO₂ (%)", format="%.1f"),
            "bp": st.column_config.TextColumn("BP (mmHg)"),
            "temperature": st.column_config.NumberColumn("Temp (°C)", format="%.1f"),
            "blood_glucose": st.column_config.NumberColumn("Glucose (mg/dL)", format="%.0f"),
            "status": st.column_config.TextColumn("Status"),
            "model_status": st.column_config.TextColumn(
                "ML model (R3)", help="What the trained model said. The final status is the more "
                                      "severe of the model and this patient's thresholds."),
            "p_critical": st.column_config.ProgressColumn(
                "Model: P(Critical)", min_value=0.0, max_value=1.0, format="percent",
                help="How sure the model is that this reading is Critical. It says Critical from the "
                     "cut-off chosen in notebook 02. The clinician, not the model, decides."),
            "sensor_error": st.column_config.TextColumn(
                "Sensor error (R9)", help="Physiologically impossible value: ignored, never raises an alert."),
            "late": st.column_config.TextColumn(
                "Arrival", help="Delivered after newer readings (R9 delay); placed by the time it was taken."),
        },
    )
    st.caption("Blank cells are missing readings or sensor errors (R9). "
               "Gaps in time are readings lost to signal dropouts.")
    export = patient_df.drop(columns=["vital_status", "reading"], errors="ignore")
    st.download_button(
        f"Download {sp} history (CSV)", export.to_csv(index=False),
        file_name=f"{sp}_history.csv", mime="text/csv", icon=":material/download:",
    )

with tab_alerts:
    st.caption(
        "The API raises one alert per Critical reading and sends it to the patient's clinician, "
        "with the patient ID, the vitals and the time the reading was taken. Duplicate or late "
        "copies of a reading never raise a second alert; sensor errors never raise one (R9)."
    )
    if alerts.empty:
        st.success("No Critical alerts for your patients so far.")
    else:
        only_this = st.toggle(f"Only {sp}", value=False)
        shown = alerts[alerts["patient_id"] == sp] if only_this else alerts
        shown = shown.assign(state=shown["acknowledged_at"].isna().map({True: "🔔 Open", False: "✔ Acknowledged"}))
        st.dataframe(
            shown[["alert_id", "patient_id", "risk_group", "timestamp", "reason", "vitals_text", "state"]],
            hide_index=True, width="stretch", height=380,
            column_config={
                "alert_id": "Alert ID",
                "patient_id": "Patient",
                "risk_group": "Risk",
                "timestamp": st.column_config.DatetimeColumn("Reading taken (UTC)", format="HH:mm"),
                "reason": "Why Critical",
                "vitals_text": st.column_config.TextColumn("Vitals at time of alert", width="large"),
                "state": "State",
            },
        )
        ack_cols = st.columns([3, 1])
        open_ids = list(open_alerts["alert_id"])
        with ack_cols[0]:
            to_ack = st.selectbox("Acknowledge an alert", open_ids, index=None,
                                  placeholder="Choose an open alert…", label_visibility="collapsed")
        with ack_cols[1]:
            if st.button("Acknowledge", disabled=to_ack is None, width="stretch"):
                api("POST", f"/api/alerts/{to_ack}/acknowledge")
                st.rerun()
        st.download_button(
            "Download alerts log (CSV)",
            alerts.drop(columns=["vitals"]).to_csv(index=False),
            file_name="alerts_log.csv", mime="text/csv", icon=":material/download:",
        )

with tab_caseload:
    overview = caseload.copy()
    overview["status"] = overview["status"].map(status_emoji).fillna(overview["status"])
    overview["diabetic"] = overview["diabetic"].map({True: "Yes", False: "No"})
    overview["last_reading_at"] = pd.to_datetime(overview["last_reading_at"], utc=True)
    order = {"🔴 Critical": 0, "🟡 Warning": 1, "🟢 Normal": 2}
    overview = overview.sort_values(by="status", key=lambda s: s.map(order))
    st.dataframe(
        overview, hide_index=True, width="stretch",
        column_config={
            "patient_id": "Patient",
            "risk_group": "Risk group",
            "diabetic": "Diabetic",
            "status": "Latest status",
            "last_reading_at": st.column_config.DatetimeColumn("Last reading (UTC)", format="HH:mm"),
            "readings": "Readings",
            "alerts": "Alerts",
        },
    )

# Live feed: re-run so new readings appear (R2)
schedule_refresh()
