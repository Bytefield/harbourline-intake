"""HTTP boundary for the single-customer Harbourline training sandbox."""
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from .sandbox import Sandbox, TicketAction, ToolError

ROOT = Path(__file__).resolve().parents[2]


def sandbox_settings(data_dir: Path | None = None) -> tuple[Path, str]:
    load_dotenv(ROOT / ".env")
    directory = data_dir or Path(os.getenv("WEEK3_DATA_DIR", str(ROOT / "logs/week3")))
    secret = os.getenv("WEEK3_SANDBOX_TOKEN")
    if not secret:
        token_file = directory / "sandbox.token"
        if not token_file.is_file():
            raise ValueError("Initialize the sandbox with python -m scripts.setup_week3")
        secret = token_file.read_text(encoding="utf-8").strip()
    if len(secret) < 32 or not secret.isascii() or not all(c.isalnum() or c in "-_" for c in secret):
        raise ValueError("The sandbox token must have 32 or more URL-safe characters")
    return directory, secret


class UpdateRequest(BaseModel):
    action: TicketAction
    approval_id: str | None = None
    simulate_503: bool = False


def make_sandbox_app(*, data_dir: Path | None = None, token: str | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        directory, secret = (data_dir, token) if data_dir is not None and token is not None else sandbox_settings(data_dir)
        directory.mkdir(parents=True, exist_ok=True)
        app.state.store = Sandbox(directory / "sandbox.sqlite", customer_scope="customer-01")
        app.state.secret = secret.encode()
        yield

    app = FastAPI(title="Harbourline ticket sandbox", lifespan=lifespan)
    bearer = HTTPBearer(auto_error=False)

    def scoped_access(
        request: Request,
        auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> Sandbox:
        if auth is None or not secrets.compare_digest(auth.credentials.encode(), request.app.state.secret):
            raise HTTPException(401, "invalid_credential", headers={"WWW-Authenticate": "Bearer"})
        return request.app.state.store

    @app.get("/customers/{policy}")
    def customer(policy: str, store: Annotated[Sandbox, Depends(scoped_access)]):
        try:
            return store.lookup_customer(policy)
        except ToolError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/tickets/update")
    def update(body: UpdateRequest, store: Annotated[Sandbox, Depends(scoped_access)]):
        try:
            outcome = store.update_ticket(body.action, body.approval_id, simulate_503=body.simulate_503)
        except ToolError as exc:
            status = {"sandbox_503": 503, "approval_required": 403, "unknown_policy": 404}.get(str(exc), 400)
            raise HTTPException(status, str(exc)) from exc
        return {"outcome": outcome}

    return app


class SandboxClient:
    def __init__(self, http: httpx.Client, store: Sandbox, token: str):
        self.http = http
        self.store = store
        self.headers = {"Authorization": f"Bearer {token}"}

    def _request(self, method: str, path: str, **kwargs):
        try:
            response = self.http.request(method, path, headers=self.headers, **kwargs)
        except httpx.TimeoutException as exc:
            raise ToolError("sandbox_timeout") from exc
        except httpx.RequestError as exc:
            raise ToolError("sandbox_unavailable") from exc
        if response.status_code == 503:
            raise ToolError("sandbox_503")
        if not response.is_success:
            error = {
                401: "invalid_credential",
                403: "approval_required",
                404: "unknown_policy",
            }.get(response.status_code, "sandbox_request_failed")
            raise ToolError(error)
        return response.json()

    def lookup_customer(self, policy: str) -> dict:
        return self._request("GET", f"/customers/{policy}")

    def search_policy(self, customer: dict, query: str) -> dict:
        return self.store.search_policy(customer, query)

    def record_approval(self, action: TicketAction) -> str:
        return self.store.record_approval(action)

    def update_ticket(self, action: TicketAction, approval_id: str | None, *, simulate_503: bool = False) -> str:
        result = self._request(
            "POST", "/tickets/update",
            json=UpdateRequest(action=action, approval_id=approval_id, simulate_503=simulate_503).model_dump(mode="json"),
        )
        return result["outcome"]

    def ticket_updated(self, run_id: str) -> bool:
        return self.store.ticket_updated(run_id)


app = make_sandbox_app()
