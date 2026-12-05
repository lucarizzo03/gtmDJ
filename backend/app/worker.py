"""Background worker: sync inboxes, run the agent, draft follow-ups.

Run with: uv run python -m app.worker
"""

import logging
from datetime import UTC, datetime

from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import select

from app.agent.followup import run_follow_ups
from app.agent.pipeline import process_pending
from app.config import get_settings
from app.crypto import TokenCipher
from app.db import make_engine, make_sessionmaker
from app.main import build_connectors, build_llm
from app.models import ConnectedAccount
from app.services.sync import sync_account

log = logging.getLogger("gtmdj.worker")


def sync_all(sessionmaker, connectors, cipher, llm, now: datetime) -> int:
    db = sessionmaker()
    try:
        accounts = db.scalars(select(ConnectedAccount).where(
            ConnectedAccount.status == "active",
            # Instagram arrives by webhook; its backfill runs on a slower schedule.
            ConnectedAccount.provider == "gmail",
        )).all()
        for a in accounts:
            sync_account(db, a, connectors[a.provider], cipher, llm, now)
        if llm is not None:
            process_pending(db, llm, None, now)  # retry anything left from webhooks
        return len(accounts)
    finally:
        db.close()


def backfill_instagram(sessionmaker, connectors, cipher, llm, now: datetime) -> int:
    db = sessionmaker()
    try:
        accounts = db.scalars(select(ConnectedAccount).where(
            ConnectedAccount.status == "active", ConnectedAccount.provider == "instagram",
        )).all()
        for a in accounts:
            sync_account(db, a, connectors[a.provider], cipher, llm, now)
        return len(accounts)
    finally:
        db.close()


def follow_ups(sessionmaker, llm, after_days: int, now: datetime) -> int:
    if llm is None:
        return 0
    db = sessionmaker()
    try:
        return len(run_follow_ups(db, llm, now, after_days))
    finally:
        db.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    sm = make_sessionmaker(make_engine(settings.database_url))
    connectors = build_connectors(settings)
    cipher = TokenCipher(settings.token_enc_key)
    llm = build_llm(settings)

    def now() -> datetime:
        return datetime.now(UTC)

    sched = BlockingScheduler(timezone="UTC")
    sched.add_job(lambda: sync_all(sm, connectors, cipher, llm, now()), "interval", minutes=2,
                  id="gmail_sync", max_instances=1, next_run_time=now())
    sched.add_job(lambda: backfill_instagram(sm, connectors, cipher, llm, now()), "interval",
                  minutes=30, id="ig_backfill", max_instances=1, next_run_time=now())
    sched.add_job(lambda: follow_ups(sm, llm, settings.follow_up_after_days, now()), "cron",
                  hour=15, id="follow_ups", max_instances=1)
    log.info("worker started")
    sched.start()


if __name__ == "__main__":
    main()
