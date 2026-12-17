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

## Week 3: Approval desk

The [Maven assignment](https://maven.com/tailabs/ai-forward-deployed-engineer/2/syllabus/modules/9f3352/227be4316a731c10) follows Priya's Harbourline ticket. The public TAI teaching example uses Meridian Clinic. This implementation follows Maven's Harbourline workflow.

From the activated environment above:

```bash
pip install -e ".[dev,week3]"
python -m scripts.setup_week3
uvicorn src.week3.http_sandbox:app --host 127.0.0.1 --port 8003
```

In a second terminal, activate the same environment and start the approval desk:

```bash
uvicorn src.week3.app:app --host 127.0.0.1 --port 8002
```

Open [the approval desk](http://127.0.0.1:8002/). Prepare the sample draft, inspect its source, and approve or reject it. For the failure path, select **Sandbox outage (503)**, prepare a draft and approve. The two attempts appear in the execution trace, and the ticket remains new. The most recent run can be restored on reload. The application is intended for a single local operator using synthetic data.

- [Graph and review interrupt](src/week3/workflow.py). The three tools are `lookup_customer`, `search_policy` and `update_ticket` in [the sandbox](src/week3/sandbox.py). The ticket tool requires an approval record tied to the exact proposed update.
- [Memory decision](docs/memory.md) and [audit format](docs/audit-log.md). Run checkpoints and sandbox state live under the ignored `logs/week3/` directory, configurable with `WEEK3_DATA_DIR`.
- `WEEK3_MAX_STEPS` defaults to six. It counts lookup, retrieval, generation and each write attempt. Waiting for review spends no steps.
- The default `WEEK3_DRAFT_MODE=fixture` uses reproducible text. Set it to `openai` to draft with the configured `MODEL_NAME` and `OPENAI_API_KEY`; only the synthetic clause is sent to the model. The same approval gate applies in both modes.
- The HTTP sandbox binds its bearer credential to one customer on the server. With the same token, the authorized policy returns 200 while an unrelated policy and an unknown policy return the same 404. Requests without a token return 401. The sandbox also enforces approval when writing. Setup generates the credential in the ignored runtime directory. The agent and sandbox load it from there or from `WEEK3_SANDBOX_TOKEN`. Both processes use the same local `WEEK3_DATA_DIR`. The client defaults to port 8003 and a three-second timeout, configurable via `WEEK3_SANDBOX_URL` and `WEEK3_SANDBOX_TIMEOUT_SECONDS`.
- Clause 4.2a is a synthetic fixture because the original Harbourline handbook was unavailable. The submitted Week 2 Filings Copilot project uses a different dataset. The committed Week 3 access trace exercises the equivalent boundary against this Harbourline sandbox.

Run `python -m scripts.run_week3` to regenerate the approved, rejected and failed-tool JSON traces and the scoped HTTP access evidence under `runs/week-3/`. Run `pytest -q` for the regression suite. Neither command needs an API key.
