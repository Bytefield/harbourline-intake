import json
from types import SimpleNamespace
import scripts.run_samples as samples
from src.intake import Intake, IntakeError


def test_runner_logs_validation_failure(tmp_path, monkeypatch):
    (tmp_path / "data/emails").mkdir(parents=True)
    for i in range(5):
        (tmp_path / "data/emails" / f"{i}.txt").write_text("hello")
    monkeypatch.setattr(samples, "ROOT", tmp_path)
    def fail(email):
        raise IntakeError("invalid", {"input_tokens":20, "output_tokens":10, "latency_ms":2, "validation_errors":["bad shape"], "stop_reason":"validation_failed"})
    monkeypatch.setattr(samples, "run", fail)
    assert samples.main() == 1
    rows = [json.loads(x) for x in (tmp_path / "runs/week-1/latest.jsonl").read_text().splitlines()]
    assert len(rows) == 5
    assert rows[0]["validation_errors"] == ["bad shape"]
    assert rows[0]["input_tokens"] == 20
