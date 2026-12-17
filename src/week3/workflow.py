import re
from time import perf_counter
from collections.abc import Callable
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from .http_sandbox import SandboxClient
from .sandbox import TicketAction, ToolError

POLICY_PATTERN = re.compile(r"\bHM-\d{5}\b", re.IGNORECASE)


class SupportState(TypedDict, total=False):
    run_id: str
    email: str
    scenario: str
    customer: dict
    clause: dict
    draft: str
    approval_id: str
    decision: str
    status: str
    error: str
    steps: int
    attempts: int
    trace: list[dict]


def event(state: SupportState, name: str, outcome: str, **redacted_args) -> list[dict]:
    trace = state.get("trace", [])
    return [*trace, {
        "sequence": len(trace) + 1,
        "name": name,
        "redacted_args": redacted_args,
        "outcome": outcome,
    }]


def ticket_action(state: SupportState) -> TicketAction:
    return TicketAction(
        run_id=state["run_id"], customer_id=state["customer"]["id"],
        clause_id=state["clause"]["clause_id"], draft=state["draft"],
    )


def fixture_draft(clause: dict) -> str:
    return f"Thanks for following up. Clause {clause['clause_id']} says: {clause['text']}"


def build_graph(sandbox: SandboxClient, checkpointer, max_steps: int, draft_reply: Callable = fixture_draft):
    graph = StateGraph(SupportState)

    def bounded(name, step):
        def run(state: SupportState):
            used = state.get("steps", 0)
            if used >= max_steps:
                return {
                    "status": "escalated", "error": "step_budget_exhausted",
                    "trace": event(state, "step_budget", "escalated", next_step=name, limit=max_steps),
                }
            started = perf_counter()
            result = step(state)
            result["trace"][len(state.get("trace", []))]["latency_ms"] = round((perf_counter() - started) * 1000, 2)
            return {"steps": used + 1, **result}
        return run

    def lookup(state: SupportState):
        policy_numbers = {match.upper() for match in POLICY_PATTERN.findall(state["email"])}
        if len(policy_numbers) != 1:
            error = "missing_policy" if not policy_numbers else "ambiguous_policy"
            return {
                "status": "needs_information", "error": error,
                "trace": event(state, "lookup_customer", error),
            }
        try:
            customer = sandbox.lookup_customer(policy_numbers.pop())
        except ToolError as exc:
            return {
                "status": "escalated", "error": str(exc),
                "trace": event(state, "lookup_customer", str(exc), policy="[redacted]"),
            }
        return {"customer": customer, "trace": event(state, "lookup_customer", "found", policy="[redacted]")}

    def search(state: SupportState):
        try:
            clause = sandbox.search_policy(state["customer"], state["email"])
        except ToolError as exc:
            return {"status": "escalated", "error": str(exc), "trace": event(state, "search_policy", str(exc))}
        return {"clause": clause, "trace": event(state, "search_policy", "found", clause_id=clause["clause_id"])}

    def draft(state: SupportState):
        try:
            text = draft_reply(state["clause"])
        except ToolError as exc:
            return {"status": "escalated", "error": str(exc), "trace": event(state, "draft", str(exc))}
        return {"draft": text, "status": "awaiting_review", "trace": event(state, "draft", "ready_for_review")}

    def review(state: SupportState):
        decision = interrupt({"draft": state["draft"], "action": "update_ticket"})
        if decision == "reject":
            return {"status": "rejected", "decision": decision, "trace": event(state, "human_review", "rejected")}
        if decision != "approve":
            return {"status": "escalated", "error": "invalid_decision", "trace": event(state, "human_review", "invalid_decision")}
        approval_id = sandbox.record_approval(ticket_action(state))
        return {
            "status": "approved", "decision": decision, "approval_id": approval_id,
            "trace": event(state, "human_review", "approved"),
        }

    def write(state: SupportState):
        attempt = state.get("attempts", 0) + 1
        try:
            result = sandbox.update_ticket(
                ticket_action(state), state.get("approval_id"),
                simulate_503=state["scenario"] == "sandbox_503",
            )
        except ToolError as exc:
            error = str(exc)
            status = "retry" if error == "sandbox_503" and attempt == 1 else "escalated"
            trace = event(state, "update_ticket", error, attempt=attempt)
            if status == "escalated":
                trace = event({"trace": trace}, "escalate", error)
            return {"status": status, "attempts": attempt, "error": error, "trace": trace}
        return {
            "status": "updated", "error": "", "attempts": attempt,
            "trace": event(state, "update_ticket", result, attempt=attempt),
        }

    graph.add_node("lookup", bounded("lookup_customer", lookup))
    graph.add_node("search", bounded("search_policy", search))
    graph.add_node("draft", bounded("draft", draft))
    graph.add_node("review", review)
    graph.add_node("write", bounded("update_ticket", write))
    graph.add_edge(START, "lookup")
    stopped = {"escalated", "needs_information"}
    graph.add_conditional_edges("lookup", lambda s: "stop" if s.get("status") in stopped else "next", {"stop": END, "next": "search"})
    graph.add_conditional_edges("search", lambda s: "stop" if s.get("status") in stopped else "next", {"stop": END, "next": "draft"})
    graph.add_conditional_edges("draft", lambda s: "review" if s["status"] == "awaiting_review" else "stop", {"review": "review", "stop": END})
    graph.add_conditional_edges("review", lambda s: "write" if s["status"] == "approved" else "stop", {"write": "write", "stop": END})
    graph.add_conditional_edges("write", lambda s: "retry" if s["status"] == "retry" else "stop", {"retry": "write", "stop": END})
    return graph.compile(checkpointer=checkpointer)
