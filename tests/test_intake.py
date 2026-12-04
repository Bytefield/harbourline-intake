import json
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from src.intake import Intake, IntakeError, run

VALID = {"category":"coverage", "missing_fields":["policy_number"], "next_action":"ask", "customer_message":"Please provide your policy number.", "confidence":0.9}

class FakeMessages:
    def __init__(self, outputs):
        self.outputs = iter(outputs)
        self.requests = []
    def create(self, **kwargs):
        self.requests.append(kwargs.copy())
        call = SimpleNamespace(type="function", id="call", function=SimpleNamespace(name="validate_intake", arguments=json.dumps(next(self.outputs))))
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=[call]))], usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5))

class FakeClient:
    def __init__(self, outputs):
        self.chat = SimpleNamespace(completions=FakeMessages(outputs))

def test_schema_rejects_bad_category():
    with pytest.raises(ValidationError):
        Intake.model_validate({**VALID, "category":"invalid"})

def test_validation_error_is_returned_to_model(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "fake")
    client = FakeClient([{**VALID, "category":"invalid"}, VALID])
    result = run("Priya email", client)
    assert result.intake.next_action == "ask"
    assert "policy_number" in result.intake.missing_fields
    assert result.model_calls == 2
    assert result.input_tokens == 20 and result.output_tokens == 10
    assert result.validation_errors
    assert "Validation failed" in str(client.chat.completions.requests[1]["messages"][-1])

def test_invalid_output_stops_after_one_retry(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "fake")
    client = FakeClient([{**VALID, "confidence":3}, {**VALID, "confidence":3}])
    with pytest.raises(IntakeError) as error:
        run("email", client)
    assert error.value.telemetry["model_calls"] == 2
    assert len(error.value.telemetry["validation_errors"]) == 2

def test_missing_policy_cannot_be_drafted(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "fake")
    client = FakeClient([{**VALID, "next_action":"draft"}, VALID])
    result = run("email", client)
    assert result.model_calls == 2
    assert result.intake.next_action == "ask"


def test_trace_records_retry_and_success(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "fake")
    result = run("email", FakeClient([{**VALID, "confidence": 2}, VALID]))
    assert [event["event"] for event in result.trace] == ["started", "model_call_started", "model_call_completed", "validation_failed", "retry_requested", "model_call_started", "model_call_completed", "validation_passed", "draft_prepared", "stopped"]


def test_model_failure_records_trace(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "fake")
    class Failing:
        def create(self, **kwargs):
            raise RuntimeError("network unavailable")
    client = SimpleNamespace(chat=SimpleNamespace(completions=Failing()))
    with pytest.raises(IntakeError) as error:
        run("email", client)
    assert error.value.telemetry["stop_reason"] == "model_error"
    assert error.value.telemetry["trace"][-1]["event"] == "model_call_failed"


def test_missing_model_and_invalid_budget(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "")
    with pytest.raises(ValueError, match="MODEL_NAME"):
        run("email")
    monkeypatch.setenv("MODEL_NAME", "fake")
    monkeypatch.setenv("MAX_STEPS", "4")
    with pytest.raises(ValueError, match="MAX_STEPS"):
        run("email")


def test_missing_tool_call_is_traced(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "fake")
    class NoTool:
        def create(self, **kwargs):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=[]))], usage=SimpleNamespace(prompt_tokens=5, completion_tokens=1))
    with pytest.raises(IntakeError) as error:
        run("email", SimpleNamespace(chat=SimpleNamespace(completions=NoTool())))
    assert error.value.telemetry["trace"][-1]["reason"] == "validation_failed"


def test_model_cannot_claim_unverified_actions(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "fake")
    result = run("billing email", FakeClient([{**VALID, "category":"billing", "missing_fields":[], "next_action":"draft", "customer_message":"Your policy is on file and your claim has been approved."}]))
    assert result.intake.customer_message == "Thank you for contacting Harbourline about your billing question. A support agent can review your request."
    assert "approved" not in result.intake.customer_message
