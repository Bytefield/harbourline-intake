const byId = (id) => document.getElementById(id);
const labels = {
  awaiting_review: "Awaiting review", updated: "Ticket updated", rejected: "Rejected",
  escalated: "Escalated", needs_information: "Needs information", interrupted: "Run interrupted",
};
const outcomes = {
  missing_policy: "Add the customer's policy number and prepare a new draft.",
  ambiguous_policy: "Confirm one policy number and prepare a new draft.",
  unknown_policy: "No matching policy is available to this workspace.",
  no_relevant_clause: "No relevant clause was found in the demo handbook.",
  sandbox_503: "The ticket service is unavailable. The run escalated without updating the ticket.",
  step_budget_exhausted: "The configured step limit was reached. The run was escalated.",
  draft_unavailable: "The drafting service is unavailable. The run was escalated.",
  draft_invalid: "The draft did not pass the citation check. The run was escalated.",
};
let current;
let busy = false;

function refreshControls() {
  const waiting = current?.status === "awaiting_review";
  const review = byId("review");
  review.hidden = !waiting;
  // The shared layout uses display:flex here, so also hide its controls explicitly.
  byId("approve").hidden = !waiting;
  byId("reject").hidden = !waiting;
  for (const id of ["run", "approve", "reject", "scenario", "email"]) byId(id).disabled = busy;
}

function render(run) {
  current = run;
  localStorage.setItem("harbourline-week3-run", run.run_id);
  byId("empty").hidden = true;
  byId("result").hidden = false;
  byId("status").textContent = labels[run.status] ?? run.status;
  byId("ticket").textContent = run.ticket_status;
  byId("approval").textContent = run.approval_recorded ? "Recorded" : "None";
  byId("steps").textContent = `${run.steps} / ${run.max_steps}`;
  byId("draft-panel").hidden = !run.draft;
  byId("draft").textContent = run.draft ?? "";
  byId("source").textContent = run.clause ? `Clause ${run.clause.clause_id} | ${run.clause.source}` : "";
  byId("clause").textContent = run.clause?.text ?? "";
  byId("outcome").textContent = run.error ? (outcomes[run.error] ?? run.error) :
    (run.status === "rejected" ? "The sandbox ticket remains unchanged." : "");
  byId("trace-empty").hidden = true;
  byId("download").disabled = false;
  byId("events").replaceChildren(...run.trace.map((event) => {
    const row = document.createElement("div");
    row.className = "event";
    const dot = document.createElement("span");
    dot.className = "event-dot";
    const content = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = `${event.sequence}. ${event.name.replaceAll("_", " ")}`;
    const detail = document.createElement("small");
    const timing = event.latency_ms == null ? [] : [event.latency_ms + " ms"];
    const args = Object.entries(event.redacted_args).map(([key, value]) => `${key}: ${value}`);
    detail.textContent = [event.outcome.replaceAll("_", " "), ...args, ...timing].join(" | ");
    content.append(title, detail);
    row.append(dot, content);
    return row;
  }));
  refreshControls();
}

async function request(path, body) {
  if (busy) return;
  busy = true;
  refreshControls();
  byId("request-error").textContent = "";
  try {
    const options = body ? {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
    } : {};
    const response = await fetch(path, options);
    if (!response.ok) {
      if (!body && response.status === 404) {
        localStorage.removeItem("harbourline-week3-run");
        return;
      }
      const result = await response.json().catch(() => ({}));
      throw new Error(typeof result.detail === "string" ? result.detail : "The request could not be completed.");
    }
    render(await response.json());
  } catch (error) {
    byId("request-error").textContent = error.message;
  } finally {
    busy = false;
    refreshControls();
  }
}

byId("request").addEventListener("submit", (event) => {
  event.preventDefault();
  request("/api/runs", {email: byId("email").value, scenario: byId("scenario").value});
});
for (const [id, decision] of [["approve", "approve"], ["reject", "reject"]]) {
  byId(id).addEventListener("click", () => request(`/api/runs/${current.run_id}/review`, {decision}));
}
byId("download").addEventListener("click", () => {
  const {run_id, status, steps, max_steps, ticket_status, approval_recorded, error, trace} = current;
  const exportData = {run_id, status, steps, max_steps, ticket_status, approval_recorded, error, trace};
  const url = URL.createObjectURL(new Blob([JSON.stringify(exportData, null, 2)], {type: "application/json"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = `harbourline-${run_id}.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
const saved = localStorage.getItem("harbourline-week3-run");
if (saved) request(`/api/runs/${encodeURIComponent(saved)}`);
