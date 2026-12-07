"""Draws docs/architecture.png (the README's architecture diagram).

    .venv\\Scripts\\python.exe docs\\make_architecture.py

Edit the text below and re-run it if the system changes.
"""

from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path(__file__).resolve().parent / "architecture.png"

INK = "#1f2a37"
MUTED = "#5b6573"
EDGE_C, CLOUD_C, PRES_C = "#e8f1fb", "#eef7f0", "#fdf3e6"
EDGE_L, CLOUD_L, PRES_L = "#1b6fb5", "#2e8b57", "#c77700"
BOX = "#ffffff"
ALERT = "#d64545"

fig, ax = plt.subplots(figsize=(17, 10.2), dpi=150)
ax.set_xlim(0, 17)
ax.set_ylim(0, 10.2)
ax.axis("off")


def box(x, y, w, h, title, body="", face=BOX, line=INK, lw=1.3, dashed=False, title_size=10.5,
        body_size=8.6, title_color=INK, radius=0.12):
    ax.add_patch(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={radius}", facecolor=face,
        edgecolor=line, linewidth=lw, linestyle=(0, (5, 3)) if dashed else "solid"))
    ax.text(x + 0.15, y + h - 0.14, title, ha="left", va="top", fontsize=title_size,
            fontweight="bold", color=title_color)
    if body:
        ax.text(x + 0.15, y + h - 0.45, body, ha="left", va="top", fontsize=body_size,
                color=INK, linespacing=1.35)


def arrow(x1, y1, x2, y2, color=INK, both=False):
    ax.add_patch(FancyArrowPatch(
        (x1, y1), (x2, y2), arrowstyle="<|-|>" if both else "-|>", mutation_scale=14,
        color=color, linewidth=1.6))


def label(x, y, text, color, above=True, size=8.2):
    ax.text(x, y + (0.12 if above else -0.12), text, ha="center", va="bottom" if above else "top",
            fontsize=size, color=color, linespacing=1.3)


# --- title ------------------------------------------------------------------------------
ax.text(0.3, 9.95, "Smart Vitals IPMS: system architecture", fontsize=17, fontweight="bold",
        color=INK, va="top")
ax.text(0.3, 9.5, "MedLink Community Health Trust · simulated data only (R7) · "
                  "three Docker containers from one image, started with docker compose up (R11)",
        fontsize=10, color=MUTED, va="top")

# --- layers (the white gaps between them carry the arrow labels) ----------------------------
box(0.3, 0.75, 3.6, 8.45, "EDGE LAYER", "Patient's home / ward bed", face=EDGE_C, line=EDGE_L,
    title_color=EDGE_L, title_size=11, radius=0.2)
box(5.2, 0.75, 6.7, 8.45, "BACKEND / API LAYER", "Trust server (cloud)", face=CLOUD_C, line=CLOUD_L,
    title_color=CLOUD_L, title_size=11, radius=0.2)
box(13.2, 0.75, 3.5, 8.45, "PRESENTATION LAYER", "Clinician's browser", face=PRES_C, line=PRES_L,
    title_color=PRES_L, title_size=11, radius=0.2)

# --- edge ---------------------------------------------------------------------------------
box(0.5, 4.75, 3.2, 3.5, "simulator container",
    "iot_simulator.py: one wearable\nper patient (60 patients)\n"
    "• sends each patient's CSV rows\n   in order, exactly as written:\n"
    "   one reading per simulated\n   minute (R2)\n"
    "• glucose only if diabetic\n"
    "• injects R9 faults: dropout,\n   delay, impossible value,\n   duplicate\n"
    "• logs every message",
    line=EDGE_L, lw=1.8, body_size=8.3)
box(0.5, 2.65, 3.2, 1.45, "data/demo_vitals.csv",
    "synthetic, no real patients\n60 patients × 30 readings, risk\ngroup (R1), diabetic, 5 vitals",
    body_size=8.3)
arrow(2.1, 4.1, 2.1, 4.75, color=EDGE_L)
box(0.5, 1.0, 3.2, 1.1, "Secrets: .env (git-ignored)",
    "MEDLINK_DEVICE_KEY  sensor key\nMEDLINK_PASSCODE  clinician login", body_size=8.2)

# --- backend --------------------------------------------------------------------------------
box(5.4, 2.3, 4.2, 6.0, "api container  ·  FastAPI :8000", line=CLOUD_L, lw=1.8, dashed=True,
    title_size=10)
steps = [
    ("1", "1  Validate  (R5)", "schema check (Pydantic), device key,\nknown patient ID", 0.95),
    ("2", "2  Handle bad data  (R9)", "duplicate message_id → ignored\nimpossible value → sensor error\n"
                                     "late reading → stored by time taken", 1.15),
    ("3", "3  Classify  (R3 + R10)", "random forest model_v2: Critical if\nP(Critical) ≥ 0.3; plus patient's own\n"
                                    "thresholds → the more severe wins", 1.15),
    ("4", "4  Store  (R6)", "SQLite ipms.db (Docker volume):\nreadings, alerts, thresholds", 0.95),
]
top, gap, centers = 7.75, 0.27, {}
for key, title, body, h in steps:
    box(5.55, top - h, 3.9, h, title, body, body_size=8.2, title_size=9.6)
    centers[key] = top - h / 2
    if key != "4":
        arrow(7.5, top - h, 7.5, top - h - gap, color=CLOUD_L)
    top -= h + gap

y3 = centers["3"]
box(9.8, y3 - 0.85, 1.9, 1.7, "5  Alert  (R4)",
    "Critical → ONE alert\nto the assigned\nclinician: patient ID,\nvitals, time taken",
    line=ALERT, title_color=ALERT, body_size=8.0, title_size=9.6)
arrow(9.45, y3, 9.8, y3, color=ALERT)
box(9.8, 6.3, 1.9, 2.0, "Access (R5)",
    "passcodes hashed\n(PBKDF2); bearer\ntokens (8 h); each\nclinician sees only\ntheir own patients\n(others → 403)",
    body_size=8.0, title_size=9.2)

box(5.4, 0.95, 6.3, 1.05, "Offline model training  (notebooks 01 and 02)",
    "trained on demo_vitals.csv, tested on unseen patients: recall for Critical 0.938\n"
    "→ saved as models/model_v2.joblib and copied into the api image", body_size=8.1, title_size=9.6)
arrow(7.5, 2.0, 7.5, 2.3, color=CLOUD_L)

# --- presentation -----------------------------------------------------------------------------
box(13.4, 3.95, 3.1, 4.35, "dashboard container",
    "Streamlit :8501\n"
    "• sign in (clinician_01 to _04)\n"
    "• caseload: Critical / Warning /\n   Stable, refreshed every 3 s\n"
    "• chosen patient's live vitals\n"
    "• trend charts with threshold\n   lines (R8)\n"
    "• history table + CSV (R6)\n"
    "• pop-up for new Critical alerts,\n   alerts log, acknowledge (R4)\n"
    "• threshold sliders per\n   patient (R10)",
    line=PRES_L, lw=1.8, body_size=8.2, title_size=10)
box(13.4, 1.0, 3.1, 2.2, "Clinician",
    "Signs in on a laptop or ward\nPC and sees only their own\npatients. The clinician, not\n"
    "the model, decides what to do.", body_size=8.2)
arrow(14.95, 3.2, 14.95, 3.95, color=PRES_L, both=True)

# --- connections between layers (labels sit in the white gaps) -----------------------------------
y1 = centers["1"]
arrow(3.7, y1, 5.55, y1, color=EDGE_L)
label(4.55, y1, "HTTP POST\n/api/vitals\nJSON", EDGE_L)
label(4.55, y1, "X-Device-Key\n1 per patient\nper minute", EDGE_L, above=False)

yr = 7.2
arrow(11.7, yr, 13.4, yr, color=PRES_L, both=True)
label(12.55, yr, "REST API\nbearer token", PRES_L)
label(12.55, yr, "GET patients,\nreadings, alerts\nPUT thresholds", PRES_L, above=False)

arrow(11.7, y3, 13.4, y3, color=ALERT)
label(12.55, y3, "alerts", ALERT, size=8.4)

# --- footer -----------------------------------------------------------------------------------
ax.text(0.3, 0.38,
        "Edge/cloud split: the edge only collects and sends readings; classification, storage and alerting "
        "run centrally, so every clinician sees one record and the model is updated in one place.\n"
        "Docker Compose starts the three containers (one image, three commands). Without Docker, "
        "run_demo.py starts the same three parts on one machine.",
        fontsize=8.6, color=MUTED, va="center", linespacing=1.5)

fig.savefig(OUT, bbox_inches="tight", facecolor="white")
print(f"Saved {OUT}")
