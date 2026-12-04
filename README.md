# Harbourline support intake

Reference implementation for the Maven Week 1 assignment. The five emails include the Priya email from the lesson and four synthetic examples based on its descriptions. The official sample files and handbook have not been located. No email is sent.

## Setup

Requires Python 3.11+ and an OpenAI API key for a model supporting tool calls.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Set `OPENAI_API_KEY` and `MODEL_NAME` in `.env`, then run:

```bash
python scripts/run_samples.py
```

The command writes five JSON files and `latest.jsonl` under `runs/week-1/`. Each log row records usage, latency, call count and validation errors when available. Starting a new sample run clears the previous log and removes the five previous sample JSON files before processing. A failed or interrupted run can leave incomplete output; only a complete log with five successful rows identifies a completed run. Run checks with `pytest -q`. The model can produce a validation error, but a normal run does not guarantee one; the retry tests demonstrate that path with a mock.

The model classifies the request and identifies missing fields. For coverage requests, code asks for a policy number when it cannot find one in a recognized format; if it finds one, it asks for confirmation. Every coverage result therefore requires a follow-up until an actual verification process is available. The pattern does not establish that a number is current, valid, or belongs to the sender, and a human reviews every result. The application uses review-safe reply templates so drafts do not assert unverified lookups or promise action. The original model-proposed wording is not used as the final draft.

The source and tests target the Harbourline contract.

## Assignment status

Priya’s lesson email and four synthetic examples were run using OpenAI. A simulated validation failure and retry can be recorded separately with `python scripts/validation_demo.py`; the original course materials remain to be confirmed. Week 2 requires the supplied Harbourline handbook and labelled cases; the Maven assignment should be used to resolve the current mismatch with TAI's updated standalone course pages.

## Intake desk

Start the local UI with `uvicorn src.main:app --host 127.0.0.1 --port 8000`, then open http://localhost:8000. Select a sample or paste an email, run intake, and review the result and agent activity. The activity panel records each model call, token counts, timing, validation failures, retries, and the final outcome. The single intake agent does not send emails or update records.

The local run history, including email text, is saved to `logs/intake-traces.jsonl` and ignored by Git. It is intended for local use with fictional samples; handle real customer data according to the client's privacy requirements. The API has no authentication and binds to localhost by default; it is not a production deployment.

Run automated checks and see line coverage with `pytest --cov=src --cov=scripts --cov-report=term-missing`. The UI is also available without the model for browsing samples and previous traces, but running a new intake needs a configured API key.
