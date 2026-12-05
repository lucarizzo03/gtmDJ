"""Run the agent over a thread that received new messages.

triage -> (lead) -> extract -> stage suggestion -> reply draft.
This module only reads/writes the database; it has no access to any send path.
"""

import logging
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.draft import create_draft
from app.agent.extract import apply_extraction, extract_details
from app.agent.llm import LLM, LLMError
from app.agent.stage import apply_stage_suggestion
from app.agent.triage import triage_thread
from app.models import (
    ACTIVE_STAGES,
    LEAD_CATEGORIES,
    DJProfile,
    Draft,
    DraftStatus,
    Lead,
    LeadStage,
    Thread,
    log_event,
)

log = logging.getLogger(__name__)

MIN_LEAD_CONFIDENCE = 0.5


@dataclass
class PipelineResult:
    thread_id: str
    lead_id: str | None = None
    created_lead: bool = False
    draft_id: str | None = None
    error: str | None = None


def _last_message_is_inbound(thread: Thread) -> bool:
    return bool(thread.messages) and thread.messages[-1].direction == "in"


def process_thread(db: Session, llm: LLM, thread_id: str, now: datetime) -> PipelineResult:
    thread = db.get(Thread, thread_id)
    result = PipelineResult(thread_id=thread_id)
    if thread is None:
        return result
    profile = db.get(DJProfile, thread.user_id)
    dj_name = profile.artist_name if profile else ""
    lead = db.scalar(select(Lead).where(Lead.thread_id == thread.id))

    try:
        if lead is None:
            triage = triage_thread(llm, thread, dj_name)
            is_lead = triage.category in LEAD_CATEGORIES and triage.confidence >= MIN_LEAD_CONFIDENCE
            lead = Lead(
                user_id=thread.user_id,
                thread_id=thread.id,
                contact_id=thread.contact_id,
                source=thread.provider,
                category=triage.category,
                confidence=triage.confidence,
                stage=LeadStage.NEW if is_lead else LeadStage.NOT_A_LEAD,
                summary=triage.reason,
                created_at=now,
                updated_at=now,
            )
            db.add(lead)
            db.flush()
            result.created_lead = True
            if is_lead:
                log_event(db, thread.user_id, "lead_created", thread_id=thread.id,
                          lead_id=lead.id, data={"source": thread.provider}, at=now)
        result.lead_id = lead.id

        if lead.stage in ACTIVE_STAGES:
            x = extract_details(llm, thread, lead, dj_name)
            apply_extraction(lead, thread.contact, x)
            old = lead.stage
            if new := apply_stage_suggestion(lead, x.suggested_stage):
                log_event(db, thread.user_id, "stage_changed", thread_id=thread.id,
                          lead_id=lead.id, data={"from": old, "to": new, "by": "agent"}, at=now)
            lead.updated_at = now

            if _last_message_is_inbound(thread):
                has_edited = db.scalar(select(Draft.id).where(
                    Draft.thread_id == thread.id, Draft.status == DraftStatus.EDITED,
                ))
                if not has_edited:  # never overwrite a draft the DJ is working on
                    draft = create_draft(db, llm, thread, lead, profile, now)
                    result.draft_id = draft.id
    except LLMError as e:
        log.warning("agent failed on thread %s: %s", thread_id, e)
        log_event(db, thread.user_id, "agent_error", thread_id=thread.id,
                  data={"error": str(e)}, at=now)
        result.error = str(e)

    thread.needs_agent = False
    db.flush()
    return result


def process_pending(db: Session, llm: LLM, user_id: str | None, now: datetime) -> list[PipelineResult]:
    q = select(Thread.id).where(Thread.needs_agent.is_(True))
    if user_id:
        q = q.where(Thread.user_id == user_id)
    results = [process_thread(db, llm, tid, now) for tid in db.scalars(q).all()]
    db.commit()
    return results
