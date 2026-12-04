from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.intake import IntakeError, run


def main() -> int:
    samples = sorted((ROOT / "data/emails").glob("*.txt"))
    if len(samples) != 5:
        print("Expected exactly five emails", file=sys.stderr)
        return 1
    output = ROOT / "runs/week-1"
    output.mkdir(parents=True, exist_ok=True)
    failures = 0
    with (output / "latest.jsonl").open("w", encoding="utf-8") as log:
        # Invalidate the previous log before removing old outputs; an interrupted
        # cleanup cannot appear to have a complete log for the current run.
        for path in samples:
            (output / f"{path.stem}.json").unlink(missing_ok=True)
        for path in samples:
            try:
                result = run(path.read_text(encoding="utf-8"))
                item = result.intake.model_dump(mode="json")
                (output / (path.stem + ".json")).write_text(json.dumps(item, indent=2) + "\n", encoding="utf-8")
                row = {**asdict(result), "email_id": path.stem, "prompt_version": "intake_v1", "stop_reason": "valid", "intake": item}
                print(json.dumps(item))
            except Exception as error:
                failures += 1
                row = {"email_id": path.stem, "prompt_version": "intake_v1", "stop_reason": "error", "error": str(error)}
                if isinstance(error, IntakeError):
                    row.update(error.telemetry)
                print(f"{path.name}: {error}", file=sys.stderr)
            log.write(json.dumps(row) + "\n")
            log.flush()
    return 1 if failures else 0

if __name__ == "__main__":
    raise SystemExit(main())
