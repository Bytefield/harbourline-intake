# Harbourline Week 3 audit trace

The graph writes trace events into the run checkpoint. The UI displays those events and can export them as JSON. Each event contains:

- `sequence`: event order within the run.
- `name`: the tool or workflow step.
- `redacted_args`: a fixed allowlist of audit details, such as a clause identifier or attempt number. Policy numbers are masked. Emails, drafts, credential values and customer identifiers are excluded.
- `latency_ms`: elapsed time for an automated step, including an HTTP call when applicable.
- `outcome`: an explicit success, decision, retryable error or escalation.

The review panel displays the draft separately. The export includes the run status, step count, whether approval was recorded, and the ticket status read from the sandbox database. The sample script captures both the paused state and the final outcome, using isolated temporary storage. The standby review event is derived from the pending interrupt and replaced by the actual decision in the final trace.
