"""Comprehensive integration & security tests for Phase 10.6.2 anonymous sessions.

Uses strictly isolated disposable MongoDB databases (`opsiq_test_sess_*`) and never
reads or modifies production `opsiq` records or ChromaDB.
"""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from pymongo.errors import ServerSelectionTimeoutError

from app.core.config import Settings
from app.core.exceptions import AppError
from app.db.mongo import MongoManager
from app.db.repositories.session_repo import COLLECTION_NAME as SESSION_COLLECTION
from app.db.repositories.session_repo import SessionRepository
from app.main import create_app
from app.services.session_service import (
    SessionService,
    generate_session_token,
    hash_session_token,
)


def _make_settings(tmp_path: Path, db_name: str, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "app_env": "testing",
        "mongodb_db_name": db_name,
        "mongodb_timeout_ms": 1500,
        "chroma_persist_dir": str(tmp_path / "chroma"),
        "upload_dir": str(tmp_path / "uploads"),
        "cors_origins": "http://localhost:5173,http://127.0.0.1:5173",
        "session_allowed_origins": "http://localhost:5173,http://127.0.0.1:5173",
        "session_ttl_seconds": 3600,
        "session_cookie_name": "opsiq_demo_session",
        "session_cookie_secure": False,
        "session_cookie_samesite": "lax",
        "demo_session_isolation_enabled": True,
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


@pytest.fixture
async def session_env(
    tmp_path: Path,
) -> AsyncIterator[tuple[AsyncClient, MongoManager, Settings]]:
    db_name = f"opsiq_test_sess_{uuid.uuid4().hex[:10]}"
    settings = _make_settings(tmp_path, db_name)
    app = create_app(settings)
    mongo_manager = MongoManager(settings)
    connected, err = await mongo_manager.ping()
    if not connected:
        await mongo_manager.close()
        pytest.skip(f"MongoDB unreachable: {err}")

    repo = SessionRepository(mongo_manager.database)
    try:
        await repo.ensure_indexes()
    except ServerSelectionTimeoutError as exc:
        await mongo_manager.close()
        pytest.skip(f"MongoDB unreachable: {exc}")

    app.state.mongo_manager = mongo_manager
    app.state.session_repo = repo
    app.state.session_service = SessionService(settings=settings, repository=repo)
    # Phase 10.6.2 tests session lifecycle in isolation (before template seeding).
    app.state.demo_clone_service = None

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, mongo_manager, settings

    await mongo_manager.client.drop_database(db_name)
    await mongo_manager.close()


def test_config_rejects_unsafe_cookie_and_wildcard_cors_settings() -> None:
    with pytest.raises(ValidationError, match="wildcard"):
        Settings(cors_origins="*")
    with pytest.raises(ValidationError, match="wildcard"):
        Settings(session_allowed_origins="*")
    with pytest.raises(ValidationError, match="requires SESSION_COOKIE_SECURE=True"):
        Settings(session_cookie_samesite="none", session_cookie_secure=False)
    with pytest.raises(ValidationError, match="__Host-"):
        Settings(session_cookie_name="__Host-opsiq_session", session_cookie_secure=False)
    with pytest.raises(ValidationError, match="Production mode"):
        Settings(
            app_env="production",
            demo_session_isolation_enabled=True,
            session_cookie_secure=False,
        )


def test_token_generation_entropy_and_constant_time_csrf() -> None:
    t1 = generate_session_token()
    t2 = generate_session_token()
    assert t1 != t2
    assert len(t1) >= 40
    assert hash_session_token(t1) != t1
    assert len(hash_session_token(t1)) == 64

    SessionService.validate_csrf_token("abc123", "abc123")
    with pytest.raises(AppError) as exc_missing:
        SessionService.validate_csrf_token("abc123", None)
    assert exc_missing.value.status_code == 403
    with pytest.raises(AppError) as exc_wrong:
        SessionService.validate_csrf_token("abc123", "wrong")
    assert exc_wrong.value.status_code == 403


async def test_session_indexes_include_unique_token_hash_and_no_ttl(
    session_env: tuple[AsyncClient, MongoManager, Settings],
) -> None:
    _, mongo, _ = session_env
    indexes = await mongo.database[SESSION_COLLECTION].index_information()
    assert "uniq_session_token_hash" in indexes
    assert indexes["uniq_session_token_hash"].get("unique") is True
    assert "uniq_session_id" in indexes
    assert indexes["uniq_session_id"].get("unique") is True
    assert "idx_session_expires_at" in indexes
    # Explicitly verify NO MongoDB TTL index exists before Phase 10.6.6 cleanup.
    for info in indexes.values():
        assert "expireAfterSeconds" not in info


async def test_new_session_creation_hashed_storage_cookie_attrs_and_no_log_leak(
    session_env: tuple[AsyncClient, MongoManager, Settings],
    caplog: pytest.LogCaptureFixture,
) -> None:
    client, mongo, settings = session_env
    caplog.set_level(logging.INFO)

    resp = await client.post(
        "/api/v1/session/start",
        headers={"Origin": "http://localhost:5173"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["active"] is True
    assert body["reused"] is False
    assert body["isolation_enabled"] is True
    assert body["seeded"] is False
    assert body["session_id"]
    assert body["csrf_token"]
    assert "token_hash" not in body

    set_cookie = resp.headers.get("set-cookie", "")
    assert settings.session_cookie_name in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=lax" in set_cookie
    assert "Path=/" in set_cookie
    assert f"Max-Age={settings.session_ttl_seconds}" in set_cookie
    assert "Domain=" not in set_cookie

    raw_token = client.cookies.get(settings.session_cookie_name)
    assert raw_token is not None and len(raw_token) >= 40
    assert raw_token not in resp.text
    assert raw_token not in caplog.text

    # Only SHA-256 hash stored in MongoDB; raw token is never persisted.
    stored = await mongo.database[SESSION_COLLECTION].find_one(
        {"session_id": body["session_id"]},
        {"_id": 0},
    )
    assert stored is not None
    assert stored["token_hash"] == hash_session_token(raw_token)
    assert raw_token not in str(stored)


async def test_reuse_valid_session_and_reject_invalid_revoked_or_expired_sessions(
    session_env: tuple[AsyncClient, MongoManager, Settings],
) -> None:
    client, mongo, settings = session_env

    # Public isolation mode rejects missing session on GET /session.
    missing = await client.get("/api/v1/session")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "session_required"

    # Start session
    start1 = await client.post(
        "/api/v1/session/start",
        headers={"Origin": "http://localhost:5173"},
    )
    assert start1.status_code == 201
    sid = start1.json()["session_id"]
    csrf = start1.json()["csrf_token"]

    # Reuse existing valid session idempotently
    start2 = await client.post(
        "/api/v1/session/start",
        headers={"Origin": "http://localhost:5173", "X-CSRF-Token": csrf},
    )
    assert start2.status_code == 200
    assert start2.json()["reused"] is True
    assert start2.json()["session_id"] == sid
    assert start2.json()["csrf_token"] == csrf

    # Wrong CSRF token rejected when resuming existing session
    bad_csrf = await client.post(
        "/api/v1/session/start",
        headers={"Origin": "http://localhost:5173", "X-CSRF-Token": "forged-token"},
    )
    assert bad_csrf.status_code == 403
    assert bad_csrf.json()["error"]["code"] == "csrf_token_invalid"

    # GET /session succeeds with valid cookie
    status_ok = await client.get("/api/v1/session")
    assert status_ok.status_code == 200
    assert status_ok.json()["session_id"] == sid

    # Expire session directly in test DB -> GET returns 401 session_expired
    await mongo.database[SESSION_COLLECTION].update_one(
        {"session_id": sid},
        {"$set": {"expires_at": datetime.now(UTC) - timedelta(seconds=5)}},
    )
    expired = await client.get("/api/v1/session")
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "session_expired"

    # Starting again after expiry mints a brand-new session
    renewed = await client.post(
        "/api/v1/session/start",
        headers={"Origin": "http://localhost:5173"},
    )
    assert renewed.status_code == 201
    new_sid = renewed.json()["session_id"]
    assert new_sid != sid

    # Revoked session rejected immediately
    repo = SessionRepository(mongo.database)
    assert await repo.revoke_by_session_id(new_sid) is True
    revoked = await client.get("/api/v1/session")
    assert revoked.status_code == 401
    assert revoked.json()["error"]["code"] == "session_expired"

    # Unknown opaque cookie rejected with 401 session_invalid
    client.cookies.set(settings.session_cookie_name, "nonexistent-opaque-token")
    invalid = await client.get("/api/v1/session")
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "session_invalid"


async def test_origin_rejection_and_concurrent_session_start_reuse(
    session_env: tuple[AsyncClient, MongoManager, Settings],
) -> None:
    client, mongo, _ = session_env

    # Arbitrary Origin rejected (even with a spoofed Referer header)
    bad_origin = await client.post(
        "/api/v1/session/start",
        headers={
            "Origin": "https://evil.example",
            "Referer": "http://localhost:5173/dashboard",
        },
    )
    assert bad_origin.status_code == 403
    assert bad_origin.json()["error"]["code"] == "origin_not_allowed"

    # Start one valid session, then fire 5 concurrent /session/start requests with same cookie
    first = await client.post(
        "/api/v1/session/start",
        headers={"Origin": "http://127.0.0.1:5173"},
    )
    assert first.status_code == 201
    sid = first.json()["session_id"]

    responses = await asyncio.gather(
        *[
            client.post(
                "/api/v1/session/start",
                headers={"Origin": "http://127.0.0.1:5173"},
            )
            for _ in range(5)
        ]
    )
    assert all(r.status_code == 200 for r in responses)
    assert all(r.json()["session_id"] == sid for r in responses)
    assert all(r.json()["reused"] is True for r in responses)
    assert await mongo.database[SESSION_COLLECTION].count_documents({}) == 1


async def test_production_secure_host_cookie_and_cors_headers(tmp_path: Path) -> None:
    db_name = f"opsiq_test_sess_{uuid.uuid4().hex[:10]}"
    prod_settings = _make_settings(
        tmp_path,
        db_name,
        app_env="production",
        session_cookie_name="__Host-opsiq_session",
        session_cookie_secure=True,
        session_cookie_samesite="lax",
        session_allowed_origins="https://opsiq.example",
        cors_origins="https://opsiq.example",
    )
    app = create_app(prod_settings)
    mongo_manager = MongoManager(prod_settings)
    connected, err = await mongo_manager.ping()
    if not connected:
        await mongo_manager.close()
        pytest.skip(f"MongoDB unreachable: {err}")

    repo = SessionRepository(mongo_manager.database)
    await repo.ensure_indexes()
    app.state.mongo_manager = mongo_manager
    app.state.session_repo = repo
    app.state.session_service = SessionService(settings=prod_settings, repository=repo)
    app.state.demo_clone_service = None

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="https://opsiq.example") as client:
        # Missing Origin rejected in production
        no_origin = await client.post("/api/v1/session/start")
        assert no_origin.status_code == 403
        assert no_origin.json()["error"]["code"] == "origin_required"

        # Allowed HTTPS Origin receives Secure __Host- cookie with no Domain attribute
        ok = await client.post(
            "/api/v1/session/start",
            headers={"Origin": "https://opsiq.example"},
        )
        assert ok.status_code == 201
        cookie_header = ok.headers.get("set-cookie", "")
        assert "__Host-opsiq_session=" in cookie_header
        assert "HttpOnly" in cookie_header
        assert "Secure" in cookie_header
        assert "SameSite=lax" in cookie_header
        assert "Path=/" in cookie_header
        assert "Domain=" not in cookie_header

        # CORS preflight allows credentials & explicit X-CSRF-Token header (never *)
        preflight = await client.options(
            "/api/v1/session/start",
            headers={
                "Origin": "https://opsiq.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "X-CSRF-Token, Content-Type",
            },
        )
        assert preflight.headers.get("access-control-allow-origin") == "https://opsiq.example"
        assert preflight.headers.get("access-control-allow-credentials") == "true"
        allowed_headers = preflight.headers.get("access-control-allow-headers", "")
        assert "X-CSRF-Token" in allowed_headers
        assert "*" not in allowed_headers

    await mongo_manager.client.drop_database(db_name)
    await mongo_manager.close()


async def test_local_dev_mode_compatibility_without_cookie(tmp_path: Path) -> None:
    db_name = f"opsiq_test_sess_{uuid.uuid4().hex[:10]}"
    dev_settings = _make_settings(
        tmp_path,
        db_name,
        app_env="development",
        demo_session_isolation_enabled=False,
    )
    app = create_app(dev_settings)
    mongo_manager = MongoManager(dev_settings)
    connected, err = await mongo_manager.ping()
    if not connected:
        await mongo_manager.close()
        pytest.skip(f"MongoDB unreachable: {err}")

    repo = SessionRepository(mongo_manager.database)
    await repo.ensure_indexes()
    app.state.mongo_manager = mongo_manager
    app.state.session_repo = repo
    app.state.session_service = SessionService(settings=dev_settings, repository=repo)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        res = await client.get("/api/v1/session")
        assert res.status_code == 200
        assert res.json()["active"] is False
        assert res.json()["isolation_enabled"] is False

    await mongo_manager.client.drop_database(db_name)
    await mongo_manager.close()
