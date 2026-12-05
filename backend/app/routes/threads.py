from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.draft import create_draft
from app.agent.llm import LLM, LLMError
from app.api_schemas import (
    ContactOut,
    DraftOut,
    LeadOut,
    MessageOut,
    SendWindowOut,
    ThreadDetail,
    ThreadSummary,
)
from app.auth import current_user_id
from app.connectors.instagram import SendWindow, send_window, window_closes_at
from app.deps import get_clock, get_db, get_llm
from app.models import (
    ACTIVE_STAGES,
    DJProfile,
    Draft,
    DraftKind,
    DraftStatus,
    Lead,
    LeadStage,
    Thread,
)

router = APIRouter(prefix="/threads", tags=["threads"])


def _summary(db: Session, t: Thread) -> dict:
    lead = db.scalar(select(Lead).where(Lead.thread_id == t.id))
    pending = db.scalar(select(Draft.id).where(
        Draft.thread_id == t.id, Draft.status.in_([DraftStatus.PENDING, DraftStatus.EDITED]),
    ).order_by(Draft.created_at.desc()))
    last = t.messages[-1] if t.messages else None
    return dict(
        id=t.id,
        provider=t.provider,
        subject=t.subject,
        contact=ContactOut.model_validate(t.contact) if t.contact else None,
        last_message_at=t.last_message_at,
        last_message_preview=(last.body[:160] if last else ""),
        last_direction=last.direction if last else None,
        lead=LeadOut.model_validate(lead) if lead else None,
        pending_draft_id=pending,
    )


def compute_send_window(t: Thread, now: datetime) -> SendWindowOut:
    if t.provider != "instagram":
        return SendWindowOut(can_send=True, window="always")
    w = send_window(t.last_inbound_at, now)
    return SendWindowOut(can_send=w != SendWindow.CLOSED, window=w,
                         closes_at=window_closes_at(t.last_inbound_at))


def _owned_thread(db: Session, thread_id: str, user_id: str) -> Thread:
    t = db.get(Thread, thread_id)
    if t is None or t.user_id != user_id:
        raise HTTPException(404, "thread not found")
    return t


@router.get("", response_model=list[ThreadSummary])
def list_threads(view: str = "leads", user_id: str = Depends(current_user_id),
                 db: Session = Depends(get_db)):
    """view: leads (active pipeline, default) | needs_reply | all | other (non-leads)."""
    threads = db.scalars(select(Thread).where(Thread.user_id == user_id)
                         .order_by(Thread.last_message_at.desc())).all()
    out = []
    for t in threads:
        s = _summary(db, t)
        lead = s["lead"]
        stage = lead.stage if lead else None
        if view == "leads" and (stage is None or stage == LeadStage.NOT_A_LEAD):
            continue
        if view == "other" and stage not in (None, LeadStage.NOT_A_LEAD):
            continue
        if view == "needs_reply" and not (
            stage in ACTIVE_STAGES and s["last_direction"] == "in"
        ):
            continue
        out.append(s)
    return out


@router.get("/{thread_id}", response_model=ThreadDetail)
def get_thread(thread_id: str, user_id: str = Depends(current_user_id),
               db: Session = Depends(get_db), clock: Callable[[], datetime] = Depends(get_clock)):
    t = _owned_thread(db, thread_id, user_id)
    drafts = db.scalars(select(Draft).where(
        Draft.thread_id == t.id,
        Draft.status.in_([DraftStatus.PENDING, DraftStatus.EDITED, DraftStatus.SENDING]),
    ).order_by(Draft.created_at.desc())).all()
    return ThreadDetail(
        **_summary(db, t),
        messages=[MessageOut.model_validate(m) for m in t.messages],
        drafts=[DraftOut.model_validate(d) for d in drafts],
        send_window=compute_send_window(t, clock()),
    )


@router.post("/{thread_id}/drafts", response_model=DraftOut, status_code=201)
def regenerate_draft(thread_id: str, kind: str = DraftKind.REPLY,
                     user_id: str = Depends(current_user_id), db: Session = Depends(get_db),
                     llm: LLM | None = Depends(get_llm),
                     clock: Callable[[], datetime] = Depends(get_clock)):
    """Ask the agent for a fresh draft (replaces any untouched pending draft)."""
    if kind not in (DraftKind.REPLY, DraftKind.FOLLOW_UP):
        raise HTTPException(400, "kind must be reply or follow_up")
    if llm is None:
        raise HTTPException(503, "the drafting agent is not configured")
    t = _owned_thread(db, thread_id, user_id)
    lead = db.scalar(select(Lead).where(Lead.thread_id == t.id))
    profile = db.get(DJProfile, user_id)
    try:
        draft = create_draft(db, llm, t, lead, profile, clock(), kind=kind)
    except LLMError as e:
        raise HTTPException(502, f"could not write a draft: {e}") from e
    db.commit()
    return draft
