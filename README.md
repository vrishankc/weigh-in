# Weigh-In

A daily check-in for patients recently discharged after a heart failure admission. Track A (patient-facing). The page also shows what the care team would see.

```
pip install -r requirements.txt
cp .env.example .env        # optional: add a Gemini API key
uvicorn app:app --reload    # http://localhost:8000
python eval.py
```

Without an API key the app uses a keyword mock in place of the model. The UI shows which one is active.

Watch the video here: [text](https://www.loom.com/share/96f3e45be6594900a38c5d42bbc0516c)

## Problem
About 20% of Medicare patients hospitalized for heart failure are readmitted within 30 days ([GWTG-HF](https://pmc.ncbi.nlm.nih.gov/articles/PMC4928632)). Patients are sent home with a zone chart and asked to monitor weight and symptoms themselves. Multiple-choice check-ins miss how patients describe symptoms. Free-text check-ins need a nurse to read each one.

## Solution
The patient enters a weight and a short note. The app assigns a zone (green, yellow, red, emergency) based on the [AHA self-check plan](https://www.heart.org/en/health-topics/heart-failure) and shows a fixed message for that zone. The care team gets a card with the zone, weight change, and each finding with the patient's quote. If the note is unclear about a red or emergency symptom, the app asks the patient a yes/no question.

## Technical approach
FastAPI backend and one HTML page. About 480 lines of Python.

1. `triage.py` scans the note with regex for red-flag symptoms.
2. `extract.py` sends the note to an LLM, which returns findings from a 15-item checklist with a quote for each. Findings not on the checklist are dropped. Quotes are checked against the note.
3. If the regex and the LLM agree, the finding is used. If they disagree, the patient is asked. If the LLM call fails, the regex results are used and the check-in is flagged for nurse review.
4. The zone and the patient message come from fixed rules. The LLM does not set the zone or write to the patient.

Stubbed: storage (in memory), nurse paging, clinic phone number, weight history (one fictional patient in `data/patient.json`).

## How I built with AI
I used Claude Code as a tool for the majority of scripting/programming for this project. I scoped the task and problems thoroughly, had it draft a rough implementation, and then read the full diff and run tests before I kept anything. 

## Impact
`eval.py` runs 26 synthetic notes (negation, understatement, Spanish, typos, prompt injection, caregiver reports, weight typos). Under-triage means the assigned zone was lower than expected.

| Setup | Under-triage | Over-triage |
|---|---|---|
| Regex + keyword reader | 6 / 26 | 3 / 26 |
| Regex only (LLM down) | 4 / 26 | 8 / 26 |
| Regex + LLM (gemini-3.5-flash-lite) | 0 / 26 | 1 / 26 |

In production I would track under-triage against nurse review of sampled check-ins, follow-up questions per check-in, time from a red result to nurse contact, alerts per nurse per day, check-in completion rate, and 30-day readmissions.

## Limitations and risks
- Zones and thresholds are adapted from a patient handout and are not validated. Thresholds should be set per patient by clinicians.
- The eval set is 26 notes I wrote. It is small.
- A patient can answer a follow-up question incorrectly, which lowers the zone. The nurse card shows the answer.
- When the LLM is down, every note is flagged for review, which adds nurse workload.
- The regex is English only. Other languages depend on the LLM.
- Patient text is sent to a third-party API. Real use would need a BAA, consent, authentication, audit logs, and regulatory review.
- The eval notes and the prompt were written together, so the eval does not test unseen phrasing.

## Next steps
- Eval set labeled by nurses, using real patient phrasing
- Per-patient baselines and dry weight
- Trends across multiple days
- Nurse feedback on each card, added to the eval set
- Spanish regex
- SMS or voice input

## Time spent
2 hours spent on this end-to-end. 