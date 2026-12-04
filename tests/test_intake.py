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
    assert [event["event"] for event in result.trace] == ["started", "model_call_started", "model_call_completed", "validation_failed", "retry_requested", "model_call_started", "model_call_completed", "policy_evidence_missing", "validation_passed", "draft_prepared", "stopped"]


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


def test_coverage_without_policy_evidence_cannot_be_drafted(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "fake")
    incorrect = {**VALID, "missing_fields": [], "next_action": "draft"}
    result = run("I need a dermatologist; I don't have my policy number.", FakeClient([incorrect]))
    assert result.intake.next_action == "ask"
    assert "policy_number" in result.intake.missing_fields
    assert any(event["event"] == "policy_evidence_missing" for event in result.trace)


def test_policy_evidence_allows_coverage_draft(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "fake")
    response = {**VALID, "missing_fields": [], "next_action": "draft"}
    result = run("My policy number is HL-3912. Is a dermatologist covered?", FakeClient([response]))
    assert result.intake.next_action == "ask"
    assert "policy_number_confirmation" in result.intake.missing_fields


def test_missing_claim_identifier_is_asked_for():
    from src.intake import prepare_review_draft
    intake = Intake.model_validate({**VALID, "category": "claim", "missing_fields": ["claim_id"], "next_action": "ask"})
    assert "claim" in prepare_review_draft(intake).lower()
    assert "provide" in prepare_review_draft(intake).lower()


def test_unknown_missing_field_asks_without_reflecting_untrusted_text():
    from src.intake import prepare_review_draft
    intake = Intake.model_validate({**VALID, "category": "claim", "missing_fields": ["unknown_field<script>"], "next_action": "ask"})
    draft = prepare_review_draft(intake)
    assert "?" in draft
    assert "<script>" not in draft


def test_ambiguous_policy_text_requires_confirmation(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "fake")
    response = {**VALID, "missing_fields": [], "next_action": "draft"}
    result = run("My policy number is not available; my appointment is in 2026.", FakeClient([response]))
    assert result.intake.next_action == "ask"
    assert "policy_number" in result.intake.missing_fields


def test_multiple_missing_fields_are_requested():
    from src.intake import prepare_review_draft
    intake = Intake.model_validate({**VALID, "category": "claim", "missing_fields": ["policy_number", "claim_id", "unrecognized"], "next_action": "ask"})
    draft = prepare_review_draft(intake)
    assert "policy number" in draft and "claim ID" in draft
    assert "other relevant details" in draft


@pytest.mark.parametrize("email", [
    "My old policy number is HL-123, but I don't have my current number.",
    "Please check coverage.\n> My policy number is HL-123",
    "My policy number is HL-3912. Is a dermatologist covered?",
])
def test_coverage_needs_human_confirmation_even_when_number_appears(monkeypatch, email):
    monkeypatch.setenv("MODEL_NAME", "fake")
    response = {**VALID, "missing_fields": [], "next_action": "draft"}
    result = run(email, FakeClient([response]))
    assert result.intake.next_action == "ask"
    assert "policy_number_confirmation" in result.intake.missing_fields
    assert "confirm" in result.intake.customer_message.lower()


@pytest.mark.parametrize("category,field", [("claim", "claim_id"), ("billing", "billing_amount"), ("other", "unknown")])
def test_any_missing_field_cannot_be_drafted(monkeypatch, category, field):
    monkeypatch.setenv("MODEL_NAME", "fake")
    wrong = {**VALID, "category": category, "missing_fields": [field], "next_action": "draft"}
    corrected = {**wrong, "next_action": "ask"}
    result = run("Customer request", FakeClient([wrong, corrected]))
    assert result.model_calls == 2
    assert result.intake.next_action == "ask"
    assert result.validation_errors


def test_confirmation_and_missing_claim_are_distinct_requests():
    from src.intake import prepare_review_draft
    intake = Intake.model_validate({**VALID, "missing_fields": ["policy_number_confirmation", "claim_id"], "next_action": "ask"})
    draft = prepare_review_draft(intake)
    assert "confirm your policy number" in draft
    assert "provide your claim ID" in draft
