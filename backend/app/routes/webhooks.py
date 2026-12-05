"""Meta (Instagram) webhooks: verification handshake and inbound DM events."""

import json
import logging
from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import select

from app.agent.llm import LLM
from app.agent.pipeline import process_thread
from app.config import Settings
from app.connectors.instagram import parse_webhook, verify_signature
from app.deps import get_clock, get_llm, get_settings_dep
from app.ingest import ingest_messages
from app.models import ConnectedAccount

log = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.get("/meta", response_class=PlainTextResponse)
def verify(request: Request, settings: Settings = Depends(get_settings_dep)):
    q = request.query_params
    if (q.get("hub.mode") == "subscribe" and settings.meta_webhook_verify_token
            and q.get("hub.verify_token") == settings.meta_webhook_verify_token):
        return q.get("hub.challenge", "")
    raise HTTPException(403, "verification failed")


def _run_agent(sessionmaker, llm: LLM, thread_ids: list[str], now: datetime) -> None:
    db = sessionmaker()
    try:
        for tid in thread_ids:
            process_thread(db, llm, tid, now)
            db.commit()
    finally:
        db.close()


@router.post("/meta")
async def receive(request: Request, background: BackgroundTasks,
                  settings: Settings = Depends(get_settings_dep),
                  llm: LLM | None = Depends(get_llm),
                  clock: Callable[[], datetime] = Depends(get_clock)):
    raw = await request.body()
    if not verify_signature(settings.instagram_app_secret, raw,
                            request.headers.get("x-hub-signature-256")):
        raise HTTPException(403, "bad signature")
    try:
        payload = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "invalid json") from None

    sessionmaker = request.app.state.sessionmaker
    db = sessionmaker()
    to_process: list[str] = []
    try:
        for ig_account_id, messages in parse_webhook(payload).items():
            accounts = db.scalars(select(ConnectedAccount).where(
                ConnectedAccount.provider == "instagram",
                ConnectedAccount.external_id == ig_account_id,
                ConnectedAccount.status != "disconnected",
            )).all()
            for account in accounts:
                to_process.extend(ingest_messages(db, account, messages))
        db.commit()
    finally:
        db.close()

    if to_process and llm is not None:
        background.add_task(_run_agent, sessionmaker, llm, to_process, clock())
    return {"ok": True}
