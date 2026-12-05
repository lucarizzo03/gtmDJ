from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api_schemas import DraftEdit, DraftOut, SendIn
from app.auth import current_user_id
from app.crypto import TokenCipher
from app.deps import get_cipher, get_clock, get_connectors, get_db
from app.models import SENDABLE_DRAFT_STATUSES, Draft, DraftStatus, log_event
from app.services.sending import SendError, send_draft

router = APIRouter(prefix="/drafts", tags=["drafts"])


def _owned(db: Session, draft_id: str, user_id: str) -> Draft:
    d = db.get(Draft, draft_id)
    if d is None or d.user_id != user_id:
        raise HTTPException(404, "draft not found")
    return d


@router.get("", response_model=list[DraftOut])
def list_drafts(status: str | None = None, user_id: str = Depends(current_user_id),
                db: Session = Depends(get_db)):
    q = select(Draft).where(Draft.user_id == user_id)
    if status:
        q = q.where(Draft.status == status)
    else:
        q = q.where(Draft.status.in_([s.value for s in SENDABLE_DRAFT_STATUSES]))
    return db.scalars(q.order_by(Draft.created_at.desc())).all()


@router.patch("/{draft_id}", response_model=DraftOut)
def edit_draft(draft_id: str, body: DraftEdit, user_id: str = Depends(current_user_id),
               db: Session = Depends(get_db), clock: Callable[[], datetime] = Depends(get_clock)):
    d = _owned(db, draft_id, user_id)
    if d.status not in SENDABLE_DRAFT_STATUSES:
        raise HTTPException(409, f"draft is {d.status} and cannot be edited")
    if body.body is not None:
        d.body = body.body
    if body.subject is not None:
        d.subject = body.subject
    d.status = DraftStatus.EDITED
    d.updated_at = clock()
    db.commit()
    return d


@router.post("/{draft_id}/discard", response_model=DraftOut)
def discard_draft(draft_id: str, user_id: str = Depends(current_user_id),
                  db: Session = Depends(get_db), clock: Callable[[], datetime] = Depends(get_clock)):
    d = _owned(db, draft_id, user_id)
    if d.status not in SENDABLE_DRAFT_STATUSES:
        raise HTTPException(409, f"draft is {d.status} and cannot be discarded")
    d.status = DraftStatus.DISCARDED
    d.updated_at = clock()
    log_event(db, user_id, "draft_discarded", thread_id=d.thread_id, lead_id=d.lead_id,
              at=clock())
    db.commit()
    return d


@router.post("/{draft_id}/send", response_model=DraftOut)
def send(draft_id: str, body: SendIn, user_id: str = Depends(current_user_id),
         db: Session = Depends(get_db), connectors=Depends(get_connectors),
         cipher: TokenCipher = Depends(get_cipher),
         clock: Callable[[], datetime] = Depends(get_clock)):
    """The DJ's explicit Send click. The body sent is exactly the text in the request."""
    try:
        return send_draft(db, connectors, cipher, user_id, draft_id, body.body, body.subject,
                          clock())
    except SendError as e:
        raise HTTPException(e.status_code, e.message) from e
