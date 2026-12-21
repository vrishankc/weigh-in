"""FastAPI server for Weigh-In. Run: uvicorn app:app --reload"""
import json
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import extract
from triage import ZONES, assess

ROOT = Path(__file__).parent
PATIENT = json.loads((ROOT / "data" / "patient.json").read_text())

app = FastAPI(title="Weigh-In")
PENDING = {}   # check-ins waiting on answers (in memory)
QUEUE = []     # care team queue (in memory)


class CheckIn(BaseModel):
    text: str = ""
    weight_lb: float | None = None
    checkin_id: str | None = None
    answers: dict[str, bool] = {}


@app.get("/")
def home():
    """Serves the page."""
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/patient")
def patient():
    """Returns the patient record and the active reader."""
    return {**PATIENT, "mode": extract.mode()}


@app.get("/api/queue")
def queue():
    """Returns the care team queue sorted by zone."""
    return sorted(QUEUE, key=lambda item: (-ZONES.index(item["zone"]), item["time"]))


@app.post("/api/checkin")
def checkin(body: CheckIn):
    """Handles a check-in using extract.read and triage.assess."""
    if body.checkin_id:
        # answering follow-up questions, reuse the saved reading
        draft = PENDING.get(body.checkin_id)
        if not draft:
            raise HTTPException(404, "That check-in has expired. Please start again.")
    else:
        if body.weight_lb is not None and not 60 <= body.weight_lb <= 700:
            raise HTTPException(422, "That weight doesn't look right. Please enter it in pounds.")
        findings, other_concerns = extract.read(body.text)
        draft = {"text": body.text, "weight": body.weight_lb, "findings": findings, "other_concerns": other_concerns}

    result = assess(draft["text"], draft["weight"], PATIENT["weights_lb"],
                    draft["findings"], draft["other_concerns"], body.answers)

    if result["status"] == "needs_answers":
        checkin_id = body.checkin_id or uuid.uuid4().hex
        PENDING[checkin_id] = draft
        return {**result, "checkin_id": checkin_id}

    PENDING.pop(body.checkin_id, None)
    if not extract.API_KEY:                 # label mock results
        for reason in result["reasons"]:
            reason["source"] = reason["source"].replace("AI reader", "keyword mock")
    QUEUE.append({**result, "patient": PATIENT["name"], "text": draft["text"],
                  "time": datetime.now().strftime("%H:%M:%S")})
    return result
