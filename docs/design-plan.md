# Design plan

**Name: Nojus Buisas** · **Student ID: 98024624**

Hand this in before your Week 8 session (or use the design plan form). Short answers are fine.

## 1. Your two comparisons (Output 1)
I will compare a rule-based threshold classifier against a Machine Learning classifier for detecting "Critical" patient states. I will judge them using Recall (to ensure critical events aren't missed) and Precision (to minimize false alarms and clinician alert fatigue)

## 2. Data (R2, R7, R9)
Baseline data is sourced from `data/demo_vitals.csv` The simulator `simulator/iot_simulator.py` streams readings one per cycle, tracking heart rate, SpO2, blood pressure, and temperature, with blood glucose restricted strictly to diabetic patients. To test R9, the simulator dynamically injects:
Dropouts: ~10% packet loss.
Delays: ~10% backdated timestamps.
Glitch values: ~5% impossible sensor values (e.g., HR=999).
Duplicates: ~5% re-transmitted payloads.

## 3. Your model (R3, Output 4)
Inputs: Heart rate, SpO2, systolic/diastolic blood pressure, temperature, and blood glucose (diabetics only).
Models tried Logistic Regression vs. Random Forest Classifier.
Target metric: A Recall of at least 0.90 for "Critical" classifications to guarantee that severe clinical deteriorations are successfully caught.

## 4. Architecture (R11)
Edge Layer: The Python IoT simulator `simulator/iot_simulator.py` running locally to generate and stream telemetry packets.
Backend / API Layer: A FastAPI backend server receiving and validating incoming payloads, handling R9 anomalies (de-duplication, filtering impossible values).
Presentation Layer: A clinician-facing web dashboard displaying real-time patient status streams and alert logs.

## 5. Alerts, history and dashboard (R4, R6, R8, R10)
Alerts (R4): Any incoming reading classified as "Critical" instantly triggers an automated notification/alert for clinicians.
History (R6): All telemetry records and triggered alerts are stored in a local database (SQLite) for historical trend tracking.
Dashboard (R8, R10): Clinicians view a live web interface showing patient vitals, risk stratification tiers (Low, Medium, High), and alert logs.

## 6. Security and privacy (R5, R7)
How you will control access, and protect the data.
Privacy (R7):Complianceachieved by using purely synthetic/simulated patient datasets `demo_vitals.csv` with zero real PHI.
Security (R5): Access control credentials implemented on the clinician dashboard to restrict data viewing to authorized medical staff.

## 7. The tension (Output 3)
The core trade-off is sensitivity vs. alert fatigue. Setting ultra-sensitive thresholds catches every potential emergency high recall but generates frequent false positives, risking clinician burnout and desensitization to critical alerts.

## 8. Key assumptions
I assume continuous local network connectivity between the simulator and backend, standard vital sign physiological ranges, and that clinicians can review alerts within a defined response window. (Logged in `docs/assumptions.md`).

## 9. Architecture sketch
Save it as `docs/architecture.png`.

## 10. Biggest risk and plan B
Biggest Risk: Network/API synchronization failures during live packet streaming causing data pipeline bottlenecks.
Plan B: Fall back to an offline batch evaluation script that processes `demo_vitals.csv` directly through the ML model and logs results statically for the report.