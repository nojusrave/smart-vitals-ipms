# Assumptions log

The brief: *"You are free to make reasonable assumptions ... All assumptions must be clearly stated in your report."* Add each one as you make it.

| ID | Assumption | Why it is reasonable | What changes if it is wrong |
|---|---|---|---|
| A1 | Each wearable sends one reading a minute | Typical of continuous remote monitoring; matches the brief's continuous feed. The demo speeds this up (1 simulated minute = 2 s) | Faster readings mean more messages: the API handled 100 readings in about 2.5 s locally, but a real ward would need load testing |
| A2 | The Normal / Warning / Critical labels in `demo_vitals.csv` come from threshold rules | No real patient data is allowed (R7), so labels must be simulated | The model may partly re-learn the rules rather than real deterioration: discussed as a limitation |
| A3 | Each patient's risk group (Low / Medium / High) is known in advance from their conditions, and does not change during monitoring | A care team would assign it at referral; the dataset provides it | If risk changes (e.g. a new diagnosis), the group would need updating from the patient's record and history |
| A4 | Replaying each patient's 30 CSV rows in order (and looping) is an acceptable stand-in for a live sensor | The brief allows simulation; it keeps every streamed value traceable to the dataset | Real vitals change gradually; the CSV rows are independent, so the trend charts jump between minutes and repeat after 30 minutes |
| A5 | Glucose is measured only for patients with diabetes | A project data rule (data card and simulator): glucose monitoring is part of diabetes care | Non-diabetic patients with high glucose would be missed |
| A6 | Each patient is assigned to exactly one clinician (4 clinicians × 15 patients) | Simple caseload model for a prototype | Shared care or cover for absent staff would need team-based access rules and alert hand-over |
| A7 | One shared passcode for the demo clinician accounts, and one shared sensor key | Keeps the prototype runnable; both come from `.env`, never the code | A real system needs a personal password (or NHS smartcard / single sign-on) per clinician and a separate key or certificate per device |
| A8 | Clinicians check the dashboard during their shift and act on alerts | The alert appears on the dashboard and in the alerts log | If nobody is watching, an alert is not seen: a real system would also page or message the clinician and escalate unacknowledged alerts |
| A9 | Values outside the ranges in `src/vitals.py` (e.g. heart rate above 250, SpO2 above 100%) are sensor errors, not real readings | These values are not compatible with a living patient | An extreme but real reading would be ignored instead of raising an alert |
| A10 | The simulated clock (time the reading was taken) is correct, and devices' clocks agree | Late readings are ordered by this time (T8) | Real device clocks drift; a wrong clock would put readings in the wrong order |
| A11 | Plain HTTP on one machine is acceptable for the prototype | All parts run locally with synthetic data | Any real deployment must use HTTPS / TLS between all parts |
