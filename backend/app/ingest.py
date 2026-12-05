"""Store normalized provider messages as contacts, threads and messages."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.connectors.base import NormalizedMessage
from app.models import ConnectedAccount, Contact, Direction, Message, Thread, log_event


def _upsert_contact(db: Session, account: ConnectedAccount, m: NormalizedMessage) -> Contact:
    contact = db.scalar(select(Contact).where(
        Contact.user_id == account.user_id,
        Contact.provider == account.provider,
        Contact.handle == m.counterpart_handle,
    ))
    if contact is None:
        contact = Contact(
            user_id=account.user_id,
            provider=account.provider,
            handle=m.counterpart_handle,
            display_name=m.counterpart_name,
        )
        db.add(contact)
        db.flush()
    elif m.counterpart_name and not contact.display_name:
        contact.display_name = m.counterpart_name
    return contact


def _upsert_thread(db: Session, account: ConnectedAccount, m: NormalizedMessage,
                   contact: Contact) -> Thread:
    thread = db.scalar(select(Thread).where(
        Thread.account_id == account.id, Thread.external_thread_id == m.external_thread_id,
    ))
    if thread is None:
        thread = Thread(
            user_id=account.user_id,
            account_id=account.id,
            provider=account.provider,
            external_thread_id=m.external_thread_id,
            contact_id=contact.id,
            subject=m.subject,
        )
        db.add(thread)
        db.flush()
    if not thread.subject and m.subject:
        thread.subject = m.subject
    if thread.contact_id is None:
        thread.contact_id = contact.id
    return thread


def ingest_messages(db: Session, account: ConnectedAccount,
                    messages: list[NormalizedMessage]) -> list[str]:
    """Save new messages; return ids of threads that received new inbound messages.

    Messages already stored (same provider message id in the thread) are skipped, so
    re-syncs and webhook + backfill overlap are safe.
    """
    touched: list[str] = []
    for m in sorted(messages, key=lambda x: x.sent_at):
        if not m.counterpart_handle or m.counterpart_handle == account.external_id:
            continue
        contact = _upsert_contact(db, account, m)
        thread = _upsert_thread(db, account, m, contact)
        exists = db.scalar(select(Message.id).where(
            Message.thread_id == thread.id, Message.external_message_id == m.external_message_id,
        ))
        if exists:
            continue
        db.add(Message(
            user_id=account.user_id,
            thread_id=thread.id,
            external_message_id=m.external_message_id,
            direction=m.direction,
            sender=m.sender,
            sender_name=m.sender_name,
            body=m.body,
            sent_at=m.sent_at,
            rfc822_message_id=m.rfc822_message_id,
        ))
        if thread.last_message_at is None or m.sent_at > thread.last_message_at:
            thread.last_message_at = m.sent_at
        if m.direction == Direction.IN:
            if thread.last_inbound_at is None or m.sent_at > thread.last_inbound_at:
                thread.last_inbound_at = m.sent_at
            thread.needs_agent = True
            if thread.id not in touched:
                touched.append(thread.id)
            log_event(db, account.user_id, "message_received", thread_id=thread.id,
                      data={"provider": account.provider}, at=m.sent_at)
        else:
            log_event(db, account.user_id, "message_sent", thread_id=thread.id,
                      data={"provider": account.provider}, at=m.sent_at)
        db.flush()
    return touched
