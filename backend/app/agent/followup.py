"""Find leads that went quiet after the DJ replied and draft follow-ups."""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.draft import create_draft
from app.agent.llm import LLM, LLMError
from app.models import ACTIVE_STAGES, DJProfile, Draft, DraftKind, DraftStatus, Lead, Thread


def leads_needing_follow_up(db: Session, now: datetime, after_days: int,
                            user_id: str | None = None) -> list[Lead]:
    cutoff = now - timedelta(days=after_days)
    q = select(Lead).join(Thread, Lead.thread_id == Thread.id).where(
        Lead.stage.in_([s.value for s in ACTIVE_STAGES]),
        Thread.last_message_at <= cutoff,
    )
    if user_id:
        q = q.where(Lead.user_id == user_id)
    due = []
    for lead in db.scalars(q):
        msgs = lead.thread.messages
        if not msgs or msgs[-1].direction != "out":
            continue  # waiting on the DJ, not on them
        if lead.next_follow_up_at and lead.next_follow_up_at > now:
            continue
        open_draft = db.scalar(select(Draft.id).where(
            Draft.thread_id == lead.thread_id,
            Draft.status.in_([DraftStatus.PENDING, DraftStatus.EDITED]),
        ))
        if open_draft:
            continue
        due.append(lead)
    return due


def run_follow_ups(db: Session, llm: LLM, now: datetime, after_days: int,
                   user_id: str | None = None) -> list[str]:
    """Create follow-up drafts; return their ids."""
    created = []
    for lead in leads_needing_follow_up(db, now, after_days, user_id):
        profile = db.get(DJProfile, lead.user_id)
        try:
            d = create_draft(db, llm, lead.thread, lead, profile, now, kind=DraftKind.FOLLOW_UP)
        except LLMError:
            continue
        lead.next_follow_up_at = now + timedelta(days=after_days)
        created.append(d.id)
    db.commit()
    return created
