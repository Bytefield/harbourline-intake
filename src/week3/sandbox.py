"""Scoped tools and the approval boundary for the local Harbourline sandbox."""
import hashlib
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from pydantic import BaseModel

DEMO_CLAUSE = "In this fictional sample, an outpatient dermatologist visit requires a referral. Verify eligibility before making a coverage commitment."


class ToolError(Exception):
    pass


class TicketAction(BaseModel):
    run_id: str
    customer_id: str
    clause_id: str
    draft: str

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()


class Sandbox:
    def __init__(self, path: Path, customer_scope: str = "customer-01"):
        self.path = path
        self.customer_scope = customer_scope
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS customers (
                    id TEXT PRIMARY KEY, policy TEXT UNIQUE, plan TEXT, status TEXT
                );
                INSERT OR IGNORE INTO customers VALUES
                    ('customer-01','HM-20418','Harbour Plus','active'),
                    ('customer-02','HM-40326','Harbour Plus','active');
                CREATE TABLE IF NOT EXISTS approvals (
                    id TEXT PRIMARY KEY, run_id TEXT UNIQUE, fingerprint TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS ticket_updates (
                    run_id TEXT PRIMARY KEY, approval_id TEXT UNIQUE NOT NULL,
                    draft TEXT NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, isolation_level="IMMEDIATE")
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def lookup_customer(self, policy: str) -> dict:
        with self.connect() as db:
            row = db.execute(
                "SELECT id, plan, status FROM customers WHERE policy = ? AND id = ?",
                (policy, self.customer_scope),
            ).fetchone()
        if row is None:
            raise ToolError("unknown_policy")
        return dict(row)

    def search_policy(self, customer: dict, query: str) -> dict:
        if customer["id"] != self.customer_scope:
            raise ToolError("unknown_policy")
        if customer["plan"] != "Harbour Plus" or "dermatolog" not in query.casefold():
            raise ToolError("no_relevant_clause")
        return {"clause_id": "4.2a", "text": DEMO_CLAUSE, "source": "synthetic handbook fixture"}

    def record_approval(self, action: TicketAction) -> str:
        approval_id = f"approval-{action.run_id}"
        with self.connect() as db:
            db.execute(
                "INSERT OR IGNORE INTO approvals VALUES (?, ?, ?)",
                (approval_id, action.run_id, action.fingerprint),
            )
            row = db.execute("SELECT fingerprint FROM approvals WHERE id = ?", (approval_id,)).fetchone()
            if row["fingerprint"] != action.fingerprint:
                raise ToolError("approval_mismatch")
        return approval_id

    def update_ticket(self, action: TicketAction, approval_id: str | None, *, simulate_503: bool = False) -> str:
        if not approval_id:
            raise ToolError("approval_required")
        if action.customer_id != self.customer_scope:
            raise ToolError("unknown_policy")
        with self.connect() as db:
            record = db.execute(
                "SELECT 1 FROM approvals WHERE id = ? AND run_id = ? AND fingerprint = ?",
                (approval_id, action.run_id, action.fingerprint),
            ).fetchone()
            if record is None:
                raise ToolError("approval_required")
            if self.ticket_updated(action.run_id, db=db):
                return "already_updated"
            if simulate_503:
                raise ToolError("sandbox_503")
            result = db.execute(
                "INSERT OR IGNORE INTO ticket_updates VALUES (?, ?, ?)",
                (action.run_id, approval_id, action.draft),
            )
            return "updated" if result.rowcount else "already_updated"

    def ticket_updated(self, run_id: str, *, db=None) -> bool:
        if db is None:
            with self.connect() as connection:
                return self.ticket_updated(run_id, db=connection)
        return db.execute("SELECT 1 FROM ticket_updates WHERE run_id = ?", (run_id,)).fetchone() is not None
