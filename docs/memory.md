# Harbourline Week 3 memory decision

The LangGraph checkpoint holds the current ticket run: email, scoped lookup result, retrieved clause, draft, pending review, decision, step count and trace. It is stored locally in SQLite so an interrupted run can resume after the app restarts. Restarting the process does not delete checkpoints. For the demo, delete the local state directory after stopping the server when the runs are no longer needed.

The sandbox stores the approval and resulting ticket change separately. The approval binds the run, customer, clause and exact draft. These records describe this run. They are not retrieved as facts about a customer in a later run.

The exercise adds no cross-session agent memory. The system refuses to learn customer personal details, contact information, coverage assumptions, claims history, or decision preferences from these emails. In a real deployment, approved retention and access rules would determine which checkpoints and audit records are kept.

A subagent is unnecessary for this exercise. Lookup, search, drafting and review already form a small graph with explicit state and dedicated tools. A subagent would be worth considering if a future branch needed autonomous research with separate tools and its own context.
