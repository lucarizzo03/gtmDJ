"""The single path by which anything is sent: the DJ clicking Send on a draft.

The agent package never imports this module (enforced by a test).
"""

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.connectors.base import (
    AuthExpiredError,
    Connector,
    ConnectorError,
    ReplyContext,
    SendNotAllowedError,
)
from app.crypto import TokenCipher
from app.models import (
    SENDABLE_DRAFT_STATUSES,
    ConnectedAccount,
    Direction,
    Draft,
    DraftStatus,
    Lead,
    LeadStage,
    Message,
    Thread,
    log_event,
)
from app.services.tokens import account_ref


class SendError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def reply_context(thread: Thread) -> ReplyContext:
    inbound = [m for m in thread.messages if m.direction == Direction.IN]
    refs = [m.rfc822_message_id for m in thread.messages if m.rfc822_message_id]
    last_rfc = next((m.rfc822_message_id for m in reversed(thread.messages)
                     if m.rfc822_message_id), None)
    return ReplyContext(
        external_thread_id=thread.external_thread_id,
        counterpart_handle=thread.contact.handle if thread.contact else thread.external_thread_id,
        subject=thread.subject,
        last_rfc822_message_id=last_rfc,
        references=refs[-10:],
        last_inbound_at=inbound[-1].sent_at if inbound else thread.last_inbound_at,
    )


def send_draft(db: Session, connectors: dict[str, Connector], cipher: TokenCipher,
               user_id: str, draft_id: str, body: str, subject: str | None,
               now: datetime) -> Draft:
    draft = db.get(Draft, draft_id)
    if draft is None or draft.user_id != user_id:
        raise SendError(404, "draft not found")
    if draft.status == DraftStatus.SENT:
        return draft  # idempotent: a repeated click never sends twice
    if draft.status not in SENDABLE_DRAFT_STATUSES:
        raise SendError(409, f"draft is {draft.status} and cannot be sent")
    body = body.strip()
    if not body:
        raise SendError(400, "message body is empty")

    thread = db.get(Thread, draft.thread_id)
    account = db.get(ConnectedAccount, thread.account_id)
    if account is None or account.status == "disconnected":
        raise SendError(409, "this inbox is no longer connected")
    connector = connectors[account.provider]

    # Claim the draft atomically so concurrent clicks can't double-send.
    prior_status = draft.status
    claimed = db.execute(
        update(Draft)
        .where(Draft.id == draft.id, Draft.status.in_([s.value for s in SENDABLE_DRAFT_STATUSES]))
        .values(status=DraftStatus.SENDING)
    ).rowcount
    db.commit()
    if claimed != 1:
        raise SendError(409, "draft is already being sent")

    def release() -> None:
        db.execute(update(Draft).where(Draft.id == draft.id).values(status=prior_status))
        db.commit()

    try:
        ref = account_ref(db, account, connector, cipher, now)
        result = connector.send(ref, reply_context(thread), body, subject or draft.subject, now)
    except SendNotAllowedError as e:
        release()
        raise SendError(409, str(e)) from e
    except AuthExpiredError as e:
        release()
        account.status = "error"
        account.last_error = "Access expired. Reconnect this account."
        db.commit()
        raise SendError(409, "access expired; reconnect this account and try again") from e
    except ConnectorError as e:
        release()
        raise SendError(502, f"provider error: {e}") from e

    db.refresh(draft)
    draft.body = body
    if subject:
        draft.subject = subject
    draft.status = DraftStatus.SENT
    draft.sent_at = now
    draft.external_message_id = result.external_message_id
    exists = db.scalar(select(Message.id).where(
        Message.thread_id == thread.id,
        Message.external_message_id == result.external_message_id,
    ))
    if not exists:
        db.add(Message(
            user_id=user_id,
            thread_id=thread.id,
            external_message_id=result.external_message_id,
            direction=Direction.OUT,
            sender=account.handle or account.external_id,
            body=body,
            sent_at=now,
            rfc822_message_id=result.rfc822_message_id,
        ))
        log_event(db, user_id, "message_sent", thread_id=thread.id,
                  data={"provider": account.provider}, at=now)
    thread.last_message_at = now
    log_event(db, user_id, "draft_sent", thread_id=thread.id, lead_id=draft.lead_id,
              data={"edited": body != (draft.original_body or body), "kind": draft.kind}, at=now)

    lead = db.scalar(select(Lead).where(Lead.thread_id == thread.id))
    if lead is not None and lead.stage == LeadStage.NEW:
        lead.stage = LeadStage.QUALIFYING
        log_event(db, user_id, "stage_changed", thread_id=thread.id, lead_id=lead.id,
                  data={"from": "new", "to": "qualifying", "by": "dj_reply"}, at=now)
    db.commit()
    return draft
