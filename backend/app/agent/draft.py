"""Write reply drafts. Drafts are only ever stored; sending is the DJ's action elsewhere."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.context import render_lead, render_profile, render_thread
from app.agent.llm import LLM
from app.agent.prompts import DRAFT_SYSTEM, FOLLOW_UP_INSTRUCTION
from app.agent.schemas import DraftResult
from app.models import (
    DJProfile,
    Draft,
    DraftKind,
    DraftStatus,
    Lead,
    Thread,
    log_event,
)


def write_draft_text(llm: LLM, thread: Thread, lead: Lead | None, profile: DJProfile | None,
                     kind: str = DraftKind.REPLY) -> DraftResult:
    dj_name = profile.artist_name if profile else ""
    task = FOLLOW_UP_INSTRUCTION if kind == DraftKind.FOLLOW_UP else (
        "Write the DJ's reply to the latest message."
    )
    prompt = (
        f"DJ profile:\n{render_profile(profile)}\n\nLead record:\n{render_lead(lead)}\n\n"
        f"{render_thread(thread, dj_name)}\n\n{task}"
    )
    return llm.parse(system=DRAFT_SYSTEM, prompt=prompt, schema=DraftResult, effort="medium",
                     max_tokens=6000)


def create_draft(db: Session, llm: LLM, thread: Thread, lead: Lead | None,
                 profile: DJProfile | None, now: datetime,
                 kind: str = DraftKind.REPLY) -> Draft:
    """Generate and save a new pending draft, superseding older untouched agent drafts."""
    result = write_draft_text(llm, thread, lead, profile, kind)
    stale = db.scalars(select(Draft).where(
        Draft.thread_id == thread.id, Draft.status == DraftStatus.PENDING,
    ))
    for d in stale:
        d.status = DraftStatus.SUPERSEDED
    draft = Draft(
        user_id=thread.user_id,
        thread_id=thread.id,
        lead_id=lead.id if lead else None,
        kind=kind,
        subject=result.subject if thread.provider == "gmail" else None,
        body=result.body.strip(),
        original_body=result.body.strip(),
        status=DraftStatus.PENDING,
        created_by="agent",
        created_at=now,
        updated_at=now,
    )
    db.add(draft)
    db.flush()
    log_event(db, thread.user_id, "draft_created", thread_id=thread.id,
              lead_id=lead.id if lead else None, data={"kind": kind}, at=now)
    return draft
