"""Pull new messages for a connected account and run the agent on them."""

import logging
from datetime import datetime

from sqlalchemy.orm import Session

from app.agent.llm import LLM
from app.agent.pipeline import PipelineResult, process_thread
from app.connectors.base import AuthExpiredError, Connector, ConnectorError, NormalizedMessage
from app.crypto import TokenCipher
from app.ingest import ingest_messages
from app.models import ConnectedAccount
from app.services.tokens import account_ref

log = logging.getLogger(__name__)


def ingest_and_process(db: Session, llm: LLM | None, account: ConnectedAccount,
                       messages: list[NormalizedMessage], now: datetime) -> list[PipelineResult]:
    thread_ids = ingest_messages(db, account, messages)
    db.commit()
    results = []
    if llm is not None:
        for tid in thread_ids:
            results.append(process_thread(db, llm, tid, now))
            db.commit()
    return results


def sync_account(db: Session, account: ConnectedAccount, connector: Connector,
                 cipher: TokenCipher, llm: LLM | None, now: datetime) -> list[PipelineResult]:
    if account.status == "disconnected":
        return []
    try:
        ref = account_ref(db, account, connector, cipher, now)
        fetched = connector.fetch_messages(ref, account.sync_cursor)
    except AuthExpiredError:
        account.status = "error"
        account.last_error = "Access expired. Reconnect this account."
        db.commit()
        return []
    except ConnectorError as e:
        log.warning("sync failed for account %s: %s", account.id, e)
        account.last_error = str(e)
        db.commit()
        return []
    results = ingest_and_process(db, llm, account, fetched.messages, now)
    account.sync_cursor = fetched.cursor
    account.last_synced_at = now
    account.status = "active"
    account.last_error = None
    db.commit()
    return results
