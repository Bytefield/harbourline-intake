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


def test_failed_rerun_does_not_leave_stale_output(tmp_path, monkeypatch):
    from dataclasses import dataclass
    (tmp_path / "data/emails").mkdir(parents=True)
    for i in range(5):
        (tmp_path / "data/emails" / f"{i}.txt").write_text("hello")
    monkeypatch.setattr(samples, "ROOT", tmp_path)
    @dataclass
    class Result:
        intake: Intake
    item = Intake(category="other", missing_fields=[], next_action="draft", customer_message="Thank you", confidence=0.9)
    monkeypatch.setattr(samples, "run", lambda email: Result(item))
    assert samples.main() == 0
    assert len(list((tmp_path / "runs/week-1").glob("*.json"))) == 5
    def fail(email):
        raise IntakeError("invalid", {"stop_reason": "validation_failed", "validation_errors": ["bad shape"]})
    monkeypatch.setattr(samples, "run", fail)
    assert samples.main() == 1
    assert list((tmp_path / "runs/week-1").glob("*.json")) == []


def test_interrupted_cleanup_invalidates_previous_log(tmp_path, monkeypatch):
    import pytest
    from pathlib import Path
    (tmp_path / "data/emails").mkdir(parents=True)
    for i in range(5):
        (tmp_path / "data/emails" / f"{i}.txt").write_text("hello")
    output = tmp_path / "runs/week-1"
    output.mkdir(parents=True)
    (output / "latest.jsonl").write_text("old successful log\n")
    (output / "0.json").write_text("old result")
    monkeypatch.setattr(samples, "ROOT", tmp_path)
    original_unlink = Path.unlink
    def interrupted(path, *args, **kwargs):
        if path.name == "0.json":
            raise OSError("interrupted cleanup")
        return original_unlink(path, *args, **kwargs)
    monkeypatch.setattr(Path, "unlink", interrupted)
    with pytest.raises(OSError, match="interrupted cleanup"):
        samples.main()
    assert (output / "latest.jsonl").read_text() == ""
