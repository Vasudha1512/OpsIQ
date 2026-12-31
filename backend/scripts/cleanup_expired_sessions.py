"""Safe maintenance CLI for cleaning up expired or revoked OpsIQ demo sessions.

Safety guarantees:
- Dry-run by default: NO deletions occur unless `--apply` is explicitly supplied.
- When `--apply` is supplied, `--confirm-db <db_name>` MUST match the target MongoDB
  database name so a maintenance command can never hit the wrong database by accident.
- Never deletes `session_id="local"`, shared KB documents, templates, or ChromaDB data.
- Deletes owned messages and incidents, verifies 0 remain, and only then removes the
  corresponding `demo_sessions` record (retaining the session record on partial failure).

Usage (from `backend/`):
    # Dry-run (safe default — prints eligible counts only):
    ./venv/Scripts/python.exe scripts/cleanup_expired_sessions.py --batch-size 50

    # Explicit destructive apply with matching database confirmation:
    ./venv/Scripts/python.exe scripts/cleanup_expired_sessions.py \\
        --apply --confirm-db opsiq_public_demo --batch-size 50
"""

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.db.mongo import MongoManager  # noqa: E402
from app.db.repositories.incident_repo import IncidentRepository  # noqa: E402
from app.db.repositories.message_repo import MessageRepository  # noqa: E402
from app.db.repositories.usage_repo import UsageQuotaRepository  # noqa: E402
from app.services.session_cleanup_service import SessionCleanupService  # noqa: E402


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Clean up expired/revoked OpsIQ demo sessions (dry-run by default)."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Execute deletions. Without this flag, only a read-only dry-run executes.",
    )
    parser.add_argument(
        "--db-name",
        default=None,
        help="Optional explicit MongoDB database name override.",
    )
    parser.add_argument(
        "--confirm-db",
        default=None,
        help="Required when using --apply; must match the exact target MongoDB database name.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Maximum expired/revoked sessions to process per run (1-500, default: 50).",
    )
    return parser.parse_args()


async def _main() -> None:
    args = _parse_args()
    if args.batch_size < 1 or args.batch_size > 500:
        print("ERROR: --batch-size must be between 1 and 500.", file=sys.stderr)
        raise SystemExit(2)

    settings = get_settings()
    if args.db_name:
        settings = settings.model_copy(update={"mongodb_db_name": args.db_name})

    target_db = settings.mongodb_db_name
    if args.apply:
        if not args.confirm_db or args.confirm_db.strip() != target_db:
            print(
                f"ERROR: --apply requires --confirm-db {target_db} to prevent accidental "
                "deletions against the wrong database.",
                file=sys.stderr,
            )
            raise SystemExit(2)
        print(
            f"WARNING: Executing destructive expired-session cleanup on database '{target_db}' "
            f"(batch_size={args.batch_size}). Local ('local'), active sessions, templates, "
            "and KB data are never deleted."
        )

    mongo = MongoManager(settings)
    ok, err = await mongo.ping()
    if not ok:
        await mongo.close()
        print(f"ERROR: MongoDB unreachable: {err}", file=sys.stderr)
        raise SystemExit(1)

    try:
        service = SessionCleanupService(
            database=mongo.database,
            incident_repo=IncidentRepository(mongo.database),
            message_repo=MessageRepository(mongo.database),
            usage_repo=UsageQuotaRepository(mongo.database),
        )
        report = await service.cleanup_expired_sessions(
            apply=args.apply,
            batch_size=args.batch_size,
        )
    except Exception as exc:
        print(f"ERROR: Cleanup failed safely ({type(exc).__name__}).", file=sys.stderr)
        raise SystemExit(1) from exc
    finally:
        await mongo.close()

    print(
        f"Session cleanup ({report.mode}) db={target_db} batch_size={report.batch_size}\n"
        f"  eligible_sessions={report.eligible_sessions}\n"
        f"  estimated_messages={report.estimated_messages} "
        f"estimated_incidents={report.estimated_incidents} "
        f"estimated_quota_records={report.estimated_quota_records}\n"
        f"  cleaned_sessions={report.cleaned_sessions} "
        f"failed_sessions={report.failed_sessions}\n"
        f"  deleted_messages={report.deleted_messages} "
        f"deleted_incidents={report.deleted_incidents} "
        f"deleted_quota_records={report.deleted_quota_records} "
        f"deleted_session_records={report.deleted_session_records}"
    )
    if report.failed_sessions > 0:
        print(
            f"WARNING: {report.failed_sessions} session(s) retained for retry: "
            f"{', '.join(report.errors)}",
            file=sys.stderr,
        )
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(_main())
