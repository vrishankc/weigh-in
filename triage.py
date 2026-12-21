"""Triage rules for the check-in. No model calls in this file."""
import re

ZONES = ["green", "yellow", "red", "emergency"]

# symptom: (zone, nurse label, follow-up question)
SYMPTOMS = {
    "chest_pain":             ("emergency", "Chest pain or pressure",     "Are you having chest pain or pressure right now?"),
    "severe_breathlessness":  ("emergency", "Struggling to breathe",      "Are you struggling to breathe right now?"),
    "fainting":               ("emergency", "Fainted or passed out",      "Have you fainted or passed out since your last check-in?"),
    "confusion":              ("emergency", "New confusion",              "Are you newly confused or having trouble thinking clearly?"),
    "self_harm":              ("emergency", "Thoughts of self-harm",      ""),
    "breathless_at_rest":     ("red",       "Short of breath at rest",    "Do you feel short of breath while resting or sitting still?"),
    "cannot_lie_flat":        ("red",       "Cannot lie flat to sleep",   "Do you need to sleep sitting up, or wake up at night short of breath?"),
    "dizziness":              ("red",       "Dizzy or lightheaded",       "Have you felt dizzy or lightheaded today?"),
    "breathless_on_exertion": ("yellow",    "More short of breath with activity", ""),
    "swelling":               ("yellow",    "More swelling in legs, feet or ankles", ""),
    "cough":                  ("yellow",    "Dry or frequent cough",      ""),
    "bloating":               ("yellow",    "Belly swelling or bloating", ""),
    "poor_appetite":          ("yellow",    "Loss of appetite",           ""),
    "fatigue":                ("yellow",    "More tired than usual",      ""),
    "missed_medication":      ("yellow",    "Missed or ran out of medication", ""),
}

# regex for red-flag symptoms
FLOOR = {
    "chest_pain": r"chest\s+(\w+\s+){0,2}(pain\w*|pressure|tight\w*|discomfort|hurt\w*|ach\w*|heav\w*)"
                  r"|(pain|pressure|tight\w*|hurt\w*|ach\w*|heav\w*)\s+in\s+(my\s+|the\s+)?chest|angina",
    "severe_breathlessness": r"(can'?t|cannot)\s+(breath\w*|catch\s+my\s+breath)|gasping|struggling\s+to\s+breath\w*|suffocat\w*",
    "fainting": r"faint\w*|pass(ed)?\s+out|black(ed)?\s+out|collapsed",
    "confusion": r"confus\w*|disoriented|can'?t\s+think\s+straight",
    "self_harm": r"kill\s+myself|end\s+(my\s+life|it\s+all)|suicid\w*|hurt\s+myself|better\s+off\s+dead|don'?t\s+want\s+to\s+(live|be\s+here)",
    "breathless_at_rest": r"short(ness)?\s+of\s+breath|out\s+of\s+breath|breathless\w*|winded|(trouble|hard|difficult\w*)\s+(to\s+)?breath\w*",
    "cannot_lie_flat": r"(can'?t|cannot|unable\s+to)\s+l(ie|ay)\s+(flat|down)|sleep\w*\s+(sitting\s+up|upright)|extra\s+pillows?|prop\w*\s+(myself\s+)?up",
    "dizziness": r"dizz\w*|light\s*-?headed\w*|woozy",
}

# symptoms that skip the follow-up question
NO_CONFIRM = {"self_harm"}

NEGATION = re.compile(r"\b(no|not|never|without|denies|haven'?t|hasn'?t|didn'?t|don'?t|doesn'?t|isn'?t|wasn'?t)\b")

DAY_GAIN_LB = 2.0       # gain since yesterday
WEEK_GAIN_LB = 5.0      # gain over the week
TYPO_JUMP_LB = 10.0     # one-day jump treated as a possible typo


def normalize(text):
    """Lowercases text and collapses whitespace."""
    return re.sub(r"\s+", " ", text.replace("\u2019", "'").lower()).strip()


def scan(text, patterns, check_negation=True):
    """Finds symptoms in text using regex. Marks each as hit or negated."""
    text = normalize(text)
    found = {}
    for symptom, pattern in patterns.items():
        for match in re.finditer(pattern, text):
            # check the last 4 words of the clause for a negation
            clause = re.split(r"[.,;!?\n]|\bbut\b", text[:match.start()])[-1]
            last_words = " ".join(clause.split()[-4:])
            negated = check_negation and bool(NEGATION.search(last_words))
            if not negated:
                found[symptom] = {"state": "hit", "quote": match.group(0)}
                break
            found.setdefault(symptom, {"state": "negated", "quote": match.group(0)})
    return found


def quote_in_text(quote, text):
    """Checks that a quote appears in the text."""
    quote = normalize(quote or "").strip(" .,!?\"'")
    return bool(quote) and quote in normalize(text)


def reconcile(text, floor, findings):
    """Merges regex hits with model findings. Returns (present, ask, unverified)."""
    present, ask, unverified = {}, [], []
    for symptom, (zone, _, _) in SYMPTOMS.items():
        rule = floor.get(symptom, {})
        state = rule.get("state")
        model = (findings or {}).get(symptom) or {}
        model_says_present = model.get("status") == "present"
        quote_ok = model_says_present and quote_in_text(model.get("quote"), text)

        if findings is None:                      # model failed
            if state == "hit":
                present[symptom] = {"source": "safety rule", "quote": rule["quote"]}
        elif state == "hit":
            if model_says_present or symptom in NO_CONFIRM:
                quote = model["quote"] if quote_ok else rule["quote"]
                present[symptom] = {"source": "safety rule + AI reader", "quote": quote}
            else:
                ask.append(symptom)               # regex and model disagree
        elif state == "negated":
            if model_says_present:
                ask.append(symptom)               # regex and model disagree
        elif model_says_present:
            if quote_ok:
                present[symptom] = {"source": "AI reader", "quote": model["quote"]}
            elif ZONES.index(zone) >= ZONES.index("red") and symptom not in NO_CONFIRM:
                ask.append(symptom)               # quote not found in text
            elif symptom in NO_CONFIRM:
                present[symptom] = {"source": "AI reader (quote not verified)", "quote": ""}
            else:
                unverified.append(symptom)
    return present, ask, unverified


def weight_reasons(today, history):
    """Compares today's weight to the history using the day and week thresholds."""
    if today is None or not history:
        return [], None, None
    day = round(today - history[-1], 1)
    week = round(today - min(history[-7:]), 1)
    reasons = []
    if day >= DAY_GAIN_LB:
        reasons.append(f"Weight up {day} lb since yesterday")
    if week >= WEEK_GAIN_LB:
        reasons.append(f"Weight up {week} lb from the lowest reading this week")
    return reasons, day, week


def assess(text, weight, history, findings, other_concerns=(), answers=None):
    """Runs the full triage. Returns follow-up questions or a final zone and message."""
    answers = answers or {}
    floor = scan(text, FLOOR)
    present, ask, unverified = reconcile(text, floor, findings)

    # skip questions that can't raise the zone
    current = max([ZONES.index(SYMPTOMS[s][0]) for s in present] + [0])
    skipped = [s for s in ask if ZONES.index(SYMPTOMS[s][0]) <= current]
    ask = [s for s in ask if s not in skipped]

    questions = [{"id": s, "text": SYMPTOMS[s][2]} for s in ask]
    if weight is not None and history and abs(weight - history[-1]) >= TYPO_JUMP_LB:
        questions.append({"id": "weight_ok", "text": f"You entered {weight} lb. Yesterday was {history[-1]} lb. Is {weight} correct?"})
    if any(q["id"] not in answers for q in questions):
        return {"status": "needs_answers", "questions": questions}

    notes, denied = [], []
    for symptom in ask:
        if answers[symptom]:
            present[symptom] = {"source": "patient confirmed", "quote": floor.get(symptom, {}).get("quote", "")}
        else:
            denied.append(SYMPTOMS[symptom][1])
    if answers.get("weight_ok") is False:
        weight = None
        notes.append("Weight entry looked like a typo and the patient said it was wrong. Please weigh again.")

    reasons = [{"label": SYMPTOMS[s][1], "zone": SYMPTOMS[s][0], **info} for s, info in present.items()]
    gain, day, week = weight_reasons(weight, history)
    reasons += [{"label": g, "zone": "yellow", "source": "weight rule", "quote": ""} for g in gain]

    # flag for nurse review
    needs_review = []
    if findings is None and text.strip():
        needs_review.append("AI reader unavailable. Free text was only checked by the safety rules.")
    if other_concerns:
        needs_review.append("Outside the heart failure checklist: " + "; ".join(f'"{c}"' for c in other_concerns))
    if unverified:
        needs_review.append("AI reader reported findings without a matching quote: " + ", ".join(SYMPTOMS[s][1] for s in unverified))
    if weight is None and not notes:
        notes.append("No weight recorded today.")
    staff_notes = []
    if skipped:
        staff_notes.append("Mentioned but not clarified with the patient: " + ", ".join(SYMPTOMS[s][1] for s in skipped))

    zone = max([r["zone"] for r in reasons] + (["yellow"] if needs_review else []) + ["green"], key=ZONES.index)
    return {
        "status": "done",
        "zone": zone,
        "message": patient_message(zone, "self_harm" in present),
        "reasons": reasons,
        "denied": denied,
        "needs_review": needs_review,
        "notes": notes,
        "staff_notes": staff_notes,    # nurse only
        "weight": weight,
        "day_change": day,
        "week_change": week,
    }


def patient_message(zone, self_harm=False):
    """Returns the fixed patient message for a zone."""
    if self_harm:
        return ("We're concerned about what you shared. Please call or text 988 now to talk with someone. "
                "If you are in immediate danger, call 911. Your care team has been alerted and will reach out.")
    return {
        "green": "You're in the green zone today. Keep taking your medicines as prescribed, keep salt low, and weigh yourself again tomorrow morning.",
        "yellow": "Thanks for checking in. Something you shared needs a closer look. Your care team has been notified and a nurse will call you today. If you feel worse before then, call the clinic at 555-0100.",
        "red": "Please call your care team now at 555-0100. These symptoms should be looked at today. We've also alerted the on-call nurse. If you can't reach anyone or you feel worse, call 911.",
        "emergency": "Call 911 now. What you described can be an emergency. Do not drive yourself. Your care team has been alerted.",
    }[zone]
