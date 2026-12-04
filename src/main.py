from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.intake import IntakeError, run

ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / "logs" / "intake-traces.jsonl"
lock = Lock()
app = FastAPI(title="Harbourline Intake")
app.mount("/static", StaticFiles(directory=ROOT / "src" / "static"), name="static")

class IntakeRequest(BaseModel):
    email: str = Field(min_length=1, max_length=20000)


def save(record: dict) -> None:
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    with lock, HISTORY.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")

@app.get("/")
def index():
    return FileResponse(ROOT / "src/static/index.html")

@app.get("/health")
def health():
    return {"ok": True}

@app.get("/api/samples")
def samples():
    return [{"id": p.stem, "email": p.read_text(encoding="utf-8")} for p in sorted((ROOT / "data/emails").glob("*.txt"))]

@app.get("/api/history")
def history():
    if not HISTORY.exists():
        return []
    with lock:
        rows = HISTORY.read_text(encoding="utf-8").splitlines()
    return list(reversed([json.loads(line) for line in rows if line.strip()][-50:]))

@app.post("/api/intake")
def intake(request: IntakeRequest):
    if not request.email.strip():
        raise HTTPException(422, "Enter an email to process.")
    base = {"id": str(uuid4()), "created_at": datetime.now(timezone.utc).isoformat(), "email": request.email, "prompt_version": "intake_v1"}
    try:
        result = run(request.email)
        record = {**base, **asdict(result), "intake": result.intake.model_dump(mode="json"), "stop_reason": "valid"}
        save(record)
        return record
    except IntakeError as error:
        record = {**base, **error.telemetry, "error": str(error)}
        save(record)
        raise HTTPException(502, detail={"message": str(error), "run_id": record["id"]}) from error
    except Exception:
        record = {**base, "stop_reason": "configuration_error", "error": "Unable to start intake", "trace": [{"event": "stopped", "reason": "configuration_error"}]}
        save(record)
        raise HTTPException(503, detail={"message": "Unable to start intake. Check the server configuration.", "run_id": record["id"]})
