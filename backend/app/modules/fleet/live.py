"""Live updates over WebSockets (FR46.9, FR46.12).

Two kinds of socket connect to the API:

* /fleet/ws/live: owners and managers with the live map open. They receive every new
  position and alert for their own company.
* /fleet/ws/driver: a driver's phone sends its GPS fixes while a trip is in progress, and
  gets back the next stop and its ETA after each one.

Browsers cannot put an Authorization header on a WebSocket, so the access token goes in
the `token` query parameter. The hub keeps sockets per company, so a message can never
reach another company's map. It lives in the API process; run one API worker (as the
Docker setup does) or put a message broker behind it before scaling out.
"""

from __future__ import annotations

import asyncio
import uuid
from collections import defaultdict
from contextlib import contextmanager
from collections.abc import Iterator

import jwt
from fastapi import WebSocket
from sqlalchemy.orm import Session

from app.api.deps import company_block_message
from app.core.security import ACCESS, decode_token
from app.db.session import SessionLocal, set_current_company
from app.models import Company, User


class Hub:
    def __init__(self) -> None:
        self._sockets: dict[uuid.UUID, set[WebSocket]] = defaultdict(set)
        self._loop: asyncio.AbstractEventLoop | None = None

    async def join(self, company_id: uuid.UUID, ws: WebSocket) -> None:
        self._loop = asyncio.get_running_loop()
        self._sockets[company_id].add(ws)

    def leave(self, company_id: uuid.UUID, ws: WebSocket) -> None:
        self._sockets[company_id].discard(ws)

    def listeners(self, company_id: uuid.UUID) -> int:
        return len(self._sockets.get(company_id, ()))

    async def broadcast(self, company_id: uuid.UUID, message: dict) -> None:
        for ws in list(self._sockets.get(company_id, ())):
            try:
                await ws.send_json(message)
            except Exception:  # a closed tab: forget it
                self.leave(company_id, ws)

    def publish(self, company_id: uuid.UUID, message: dict) -> None:
        """Broadcast from ordinary (threaded) route code."""
        if self._loop is None or not self.listeners(company_id):
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self._loop:
            self._loop.create_task(self.broadcast(company_id, message))
        else:
            asyncio.run_coroutine_threadsafe(self.broadcast(company_id, message), self._loop)


hub = Hub()


def authenticate(token: str | None, roles: tuple[str, ...]) -> tuple[uuid.UUID, uuid.UUID] | None:
    """(user id, company id) for a valid access token of an active user with one of `roles`."""
    if not token:
        return None
    try:
        claims = decode_token(token, ACCESS)
    except jwt.PyJWTError:
        return None
    user_id, company_id = uuid.UUID(claims["sub"]), uuid.UUID(claims["cid"])
    with company_session(company_id) as session:
        user = session.get(User, user_id)
        company = session.get(Company, company_id)
        if user is None or not user.is_active or user.role not in roles or company is None:
            return None
        if company_block_message(company.status, company.review_note):
            return None
    return user_id, company_id


@contextmanager
def company_session(company_id: uuid.UUID) -> Iterator[Session]:
    """One transaction with the company set, like a REST request's session."""
    with SessionLocal() as session, session.begin():
        set_current_company(session, company_id)
        yield session
