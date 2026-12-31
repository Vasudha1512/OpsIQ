"""Pydantic schemas for anonymous visitor demo session management."""

from datetime import datetime

from pydantic import BaseModel


class SessionResponse(BaseModel):
    """Public session metadata returned after starting or resuming a session.

    Never includes raw session tokens or token hashes.
    """

    active: bool
    session_id: str | None = None
    csrf_token: str | None = None
    created_at: datetime | None = None
    last_seen_at: datetime | None = None
    expires_at: datetime | None = None
    seeded: bool = False
    reused: bool = False
    isolation_enabled: bool = False
