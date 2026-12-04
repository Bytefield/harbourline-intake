from dataclasses import dataclass
from fastapi.testclient import TestClient
import src.main as main
from src.intake import Intake, IntakeError


def test_health_and_samples():
    client = TestClient(main.app)
    assert client.get("/health").json() == {"ok": True}
    assert len(client.get("/api/samples").json()) == 5
    assert client.get("/").status_code == 200


def test_intake_history_and_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "HISTORY", tmp_path / "history.jsonl")
    @dataclass
    class Result:
        intake: dict
        model: str
        trace: list
        model_calls: int
        input_tokens: int
        output_tokens: int
        latency_ms: int
    monkeypatch.setattr(main, "run", lambda email: Result(Intake(category="coverage", missing_fields=["policy_number"], next_action="ask", customer_message="Please provide your policy number", confidence=0.9), "test", [{"event":"stopped","reason":"valid"}], 1, 1, 2, 5))
    client = TestClient(main.app)
    response = client.post("/api/intake", json={"email":"hello"})
    assert response.status_code == 200
    assert client.get("/api/history").json()[0]["id"] == response.json()["id"]
    def fail(email):
        raise IntakeError("Intake did not validate", {"stop_reason":"validation_failed", "trace":[{"event":"validation_failed"}]})
    monkeypatch.setattr(main, "run", fail)
    assert client.post("/api/intake", json={"email":"bad"}).status_code == 502
    assert client.get("/api/history").json()[0]["stop_reason"] == "validation_failed"
    assert client.post("/api/intake", json={"email":"   "}).status_code == 422


def test_empty_history_and_configuration_error(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "HISTORY", tmp_path / "empty.jsonl")
    client = TestClient(main.app)
    assert client.get("/api/history").json() == []
    def fail(email):
        raise ValueError("bad configuration")
    monkeypatch.setattr(main, "run", fail)
    assert client.post("/api/intake", json={"email":"hello"}).status_code == 503
    assert client.get("/api/history").json()[0]["stop_reason"] == "configuration_error"
