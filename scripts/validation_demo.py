"""Reproducible simulated validation failure; no API call is made."""
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.intake import run

class Messages:
    def __init__(self):
        self.outputs = iter([
            {"category":"unknown", "missing_fields":[], "next_action":"draft", "customer_message":"Draft", "confidence":0.9},
            {"category":"coverage", "missing_fields":["policy_number"], "next_action":"ask", "customer_message":"Please provide your policy number.", "confidence":0.9},
        ])
    def create(self, **kwargs):
        call = SimpleNamespace(type="function", id="simulated", function=SimpleNamespace(name="validate_intake", arguments=json.dumps(next(self.outputs))))
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=[call]))], usage=SimpleNamespace(prompt_tokens=0, completion_tokens=0))

if __name__ == "__main__":
    os.environ["MODEL_NAME"] = "simulated-model"
    result = run("Simulated coverage email without policy number", SimpleNamespace(chat=SimpleNamespace(completions=Messages())))
    evidence = {"kind":"simulated_validation_failure", **asdict(result), "intake":result.intake.model_dump(mode="json")}
    target = ROOT / "runs/week-1/validation-demo.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(evidence) + "\n", encoding="utf-8")
    print(f"Wrote simulated validation retry evidence to {target}")
