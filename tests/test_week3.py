import pytest
from fastapi.testclient import TestClient

from src.week3.app import make_app
from src.week3.sandbox import Sandbox, TicketAction, ToolError
from src.week3.workflow import fixture_draft

EMAIL = "My policy is HM-20418. Do I need a referral to see a dermatologist?"


def start(client, email=EMAIL, scenario="normal"):
    response = client.post("/api/runs", json={"email": email, "scenario": scenario})
    assert response.status_code == 201
    return response.json()


def decide(client, run, decision):
    return client.post(f"/api/runs/{run['run_id']}/review", json={"decision": decision})


@pytest.fixture
def client(tmp_path):
    with TestClient(make_app(data_dir=tmp_path, draft_reply=fixture_draft)) as test_client:
        yield test_client


def test_approve_resumes_after_restart_and_updates_once(tmp_path):
    def app():
        return make_app(data_dir=tmp_path, draft_reply=fixture_draft)

    with TestClient(app()) as first:
        run = start(first)
        assert run["status"] == "awaiting_review"
        assert run["clause"]["clause_id"] == "4.2a"
        assert run["ticket_status"] == "new"
        assert not run["approval_recorded"]
        assert run["trace"][-1]["outcome"] == "waiting"

    with TestClient(app()) as second:
        assert second.get(f"/api/runs/{run['run_id']}").json() == run
        approved = decide(second, run, "approve")
        assert approved.status_code == 200
        assert approved.json()["approval_recorded"]
        assert approved.json()["ticket_status"] == "updated"
        assert approved.json()["trace"][-1]["outcome"] == "updated"
        assert decide(second, run, "approve").json() == approved.json()
        assert decide(second, run, "reject").status_code == 409


def test_rejection_never_writes(client):
    run = start(client)
    result = decide(client, run, "reject").json()
    assert result["status"] == "rejected"
    assert result["ticket_status"] == "new"
    assert not result["approval_recorded"]
    assert all(event["name"] != "update_ticket" for event in result["trace"])
    assert decide(client, run, "approve").status_code == 409


def test_outage_retries_once_then_escalates_without_a_write(client):
    run = start(client, scenario="sandbox_503")
    result = decide(client, run, "approve").json()
    assert result["status"] == "escalated"
    assert result["error"] == "sandbox_503"
    assert result["ticket_status"] == "new"
    assert result["draft"] == run["draft"]
    attempts = [event for event in result["trace"] if event["name"] == "update_ticket"]
    assert [event["redacted_args"]["attempt"] for event in attempts] == [1, 2]


def test_customer_scope_returns_same_result_for_unavailable_and_unknown_policy(client):
    for policy in ("HM-40326", "HM-99999"):
        run = start(client, email=EMAIL.replace("HM-20418", policy))
        assert run["error"] == "unknown_policy"
        assert run["clause"] is None
        assert run["ticket_status"] == "new"
        assert policy not in str(run)


@pytest.mark.parametrize("extra", ["without policy", "and HM-40326"])
def test_missing_or_ambiguous_policy_pauses_dependent_work(client, extra):
    email = "Dermatology referral " + extra if extra == "without policy" else EMAIL + " " + extra
    run = start(client, email=email)
    assert run["status"] == "needs_information"
    assert len(run["trace"]) == 1
    assert run["draft"] is None


def test_write_boundary_requires_approval_bound_to_exact_draft(tmp_path):
    sandbox = Sandbox(tmp_path / "test.sqlite")
    action = TicketAction(run_id="a", customer_id="customer-01", clause_id="4.2a", draft="original")
    for invalid_id in (None, "invented"):
        with pytest.raises(ToolError, match="approval_required"):
            sandbox.update_ticket(action, invalid_id)
    approval = sandbox.record_approval(action)
    with pytest.raises(ToolError, match="approval_required"):
        sandbox.update_ticket(action.model_copy(update={"draft": "edited"}), approval)
    assert not sandbox.ticket_updated("a")
    assert sandbox.update_ticket(action, approval) == "updated"
    assert sandbox.update_ticket(action, approval) == "already_updated"


def test_budget_escalates_before_write_even_with_approval(tmp_path):
    with TestClient(make_app(data_dir=tmp_path, max_steps=3, draft_reply=fixture_draft)) as client:
        pending = start(client)
        result = decide(client, pending, "approve").json()
        assert result["error"] == "step_budget_exhausted"
        assert result["status"] == "escalated"
        assert result["steps"] == 3
        assert result["ticket_status"] == "new"


def test_ui_and_health(client):
    assert client.get("/health").json() == {"ok": True}
    assert "Approval desk" in client.get("/").text
    assert client.get("/intake-style.css").status_code == 200
    assert client.get("/approval-assets/app.js").status_code == 200
    assert client.post("/api/runs", json={"email": " ", "scenario": "normal"}).status_code == 422
