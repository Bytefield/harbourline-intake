from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from openai import OpenAI
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, ValidationError

load_dotenv()
ROOT = Path(__file__).resolve().parents[1]

class Intake(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Literal["coverage", "billing", "claim", "other"]
    missing_fields: list[str]
    next_action: Literal["ask", "draft"]
    customer_message: str
    confidence: float = Field(ge=0, le=1)

@dataclass
class Result:
    intake: Intake
    input_tokens: int
    output_tokens: int
    latency_ms: int
    model_calls: int
    validation_errors: list[str]
    model: str
    trace: list[dict]

class IntakeError(Exception):
    def __init__(self, message, telemetry):
        super().__init__(message)
        self.telemetry = telemetry

def prepare_review_draft(intake: Intake) -> str:
    """Use review-safe wording; no assertion that a lookup or action occurred."""
    if intake.next_action == "ask":
        if "policy_number" in intake.missing_fields:
            return "Thank you for contacting Harbourline. Please provide your policy number so a support agent can review your request."
        return "Thank you for contacting Harbourline. A support agent can review your request and ask for any additional information needed."
    if intake.category == "other":
        return "Thank you for contacting Harbourline. A support agent can review your message."
    return f"Thank you for contacting Harbourline about your {intake.category} question. A support agent can review your request."

def run(email: str, client=None) -> Result:
    model = os.environ.get("MODEL_NAME", "").strip()
    if not model:
        raise ValueError("Set MODEL_NAME in .env")
    max_steps = int(os.environ.get("MAX_STEPS", "3"))
    if not 1 <= max_steps <= 3:
        raise ValueError("MAX_STEPS must be between 1 and 3")
    client = client or OpenAI(max_retries=0)
    prompt = (ROOT / "prompts/intake_v1.md").read_text(encoding="utf-8")
    messages = [{"role": "system", "content": prompt}, {"role": "user", "content": email}]
    started = time.perf_counter()
    input_tokens = output_tokens = 0
    errors = []
    trace = [{"event": "started", "model": model, "prompt_version": "intake_v1"}]
    for step in range(max_steps):
        call_started = time.perf_counter()
        trace.append({"event": "model_call_started", "call": step + 1})
        try:
            response = client.chat.completions.create(
            model=model, max_tokens=int(os.environ.get("MAX_TOKENS", "1000")),
            messages=messages,
            tools=[{"type": "function", "function": {"name": "validate_intake", "description": "Submit an intake for validation", "strict": True, "parameters": Intake.model_json_schema()}}],
            tool_choice={"type": "function", "function": {"name": "validate_intake"}},
            parallel_tool_calls=False,
            )
        except Exception as error:
            trace.append({"event": "model_call_failed", "call": step + 1, "error": type(error).__name__})
            raise IntakeError("Model request failed", {"model": model, "input_tokens": input_tokens, "output_tokens": output_tokens, "latency_ms": round((time.perf_counter()-started)*1000), "model_calls": step+1, "validation_errors": errors, "stop_reason": "model_error", "trace": trace}) from error
        trace.append({"event": "model_call_completed", "call": step + 1, "input_tokens": response.usage.prompt_tokens, "output_tokens": response.usage.completion_tokens, "latency_ms": round((time.perf_counter()-call_started)*1000)})
        input_tokens += response.usage.prompt_tokens
        output_tokens += response.usage.completion_tokens
        message = response.choices[0].message
        calls = message.tool_calls or []
        if len(calls) != 1 or calls[0].type != "function" or calls[0].function.name != "validate_intake":
            errors.append("Model did not return exactly one validate_intake call")
            trace.append({"event": "validation_failed", "call": step + 1, "detail": errors[-1]})
            break
        call = calls[0]
        try:
            intake = Intake.model_validate_json(call.function.arguments)
            if intake.category == "coverage" and "policy_number" in intake.missing_fields and intake.next_action != "ask":
                raise ValueError("Missing policy_number requires next_action ask")
            intake.customer_message = prepare_review_draft(intake)
            trace.append({"event": "validation_passed", "call": step + 1})
            trace.append({"event": "draft_prepared", "detail": "Review-safe template applied by the application"})
            trace.append({"event": "stopped", "reason": "valid"})
            return Result(intake, input_tokens, output_tokens, round((time.perf_counter()-started)*1000), step+1, errors, model, trace)
        except (ValidationError, ValueError) as error:
            errors.append(str(error))
            trace.append({"event": "validation_failed", "call": step + 1, "detail": str(error)})
            if len(errors) >= 2 or step + 1 >= max_steps:
                break
            trace.append({"event": "retry_requested", "call": step + 1})
            messages.extend([
                {"role": "assistant", "content": None, "tool_calls": [{"id": call.id, "type": "function", "function": {"name": call.function.name, "arguments": call.function.arguments}}]},
                {"role": "tool", "tool_call_id": call.id, "content": f"Validation failed: {error}. Correct the intake and call validate_intake again."},
            ])
    trace.append({"event": "stopped", "reason": "validation_failed"})
    raise IntakeError("Intake did not validate", {"model":model, "input_tokens":input_tokens, "output_tokens":output_tokens, "latency_ms":round((time.perf_counter()-started)*1000), "model_calls":step+1, "validation_errors":errors, "stop_reason":"validation_failed", "trace": trace})
