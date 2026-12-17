"""Generate reproducible audit evidence from the local sandbox."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from src.week3.app import make_app
from src.week3.workflow import fixture_draft

ROOT = Path(__file__).resolve().parents[1]
EMAIL = "Hi, my policy number is HM-20418. Do I need a referral to see a dermatologist next week? Thanks, Priya."


def main():
    target = ROOT / "runs/week-3"
    target.mkdir(parents=True, exist_ok=True)
    cases = (
        ("happy-path", "normal", "approve", "updated", "updated"),
        ("reject-path", "normal", "reject", "rejected", "new"),
        ("failed-tool", "sandbox_503", "approve", "escalated", "new"),
    )
    exports = {}
    with TemporaryDirectory() as directory:
        with TestClient(make_app(data_dir=Path(directory), max_steps=6, draft_reply=fixture_draft)) as client:
            for name, scenario, decision, status, ticket_status in cases:
                response = client.post("/api/runs", json={"email": EMAIL, "scenario": scenario})
                response.raise_for_status()
                pending = response.json()
                if pending["status"] != "awaiting_review" or pending["ticket_status"] != "new":
                    raise RuntimeError(f"{name}: expected a pending review and an unchanged ticket")
                response = client.post(f"/api/runs/{pending['run_id']}/review", json={"decision": decision})
                response.raise_for_status()
                result = response.json()
                if (result["status"], result["ticket_status"]) != (status, ticket_status):
                    raise RuntimeError(f"{name}: unexpected outcome")
                if scenario == "sandbox_503":
                    attempts = [item["outcome"] for item in result["trace"] if item["name"] == "update_ticket"]
                    if attempts != ["sandbox_503", "sandbox_503"]:
                        raise RuntimeError("Expected an initial 503 and exactly one retry")
                fields = ("run_id", "status", "ticket_status", "approval_recorded", "steps", "max_steps", "error", "trace")
                exports[name] = {
                    "fixture": "priya-follow-up",
                    "scenario": scenario,
                    "before_review": {field: pending[field] for field in fields},
                    "after_review": {field: result[field] for field in fields},
                }
    for name, record in exports.items():
        path = target / f"{name}.json"
        path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        print(f"{name}: {record['after_review']['status']} ({record['after_review']['ticket_status']})")


if __name__ == "__main__":
    main()
