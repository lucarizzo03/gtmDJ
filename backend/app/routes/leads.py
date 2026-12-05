from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api_schemas import BookingOut, BookLeadIn, LeadOut, LeadUpdate
from app.auth import current_user_id
from app.deps import get_clock, get_db
from app.models import DJProfile, Lead, LeadStage, log_event
from app.services.bookings import book_lead

router = APIRouter(prefix="/leads", tags=["leads"])


def _owned(db: Session, lead_id: str, user_id: str) -> Lead:
    lead = db.get(Lead, lead_id)
    if lead is None or lead.user_id != user_id:
        raise HTTPException(404, "lead not found")
    return lead


@router.get("", response_model=list[LeadOut])
def list_leads(stage: str | None = None, include_non_leads: bool = False,
               user_id: str = Depends(current_user_id), db: Session = Depends(get_db)):
    q = select(Lead).where(Lead.user_id == user_id)
    if stage:
        q = q.where(Lead.stage == stage)
    elif not include_non_leads:
        q = q.where(Lead.stage != LeadStage.NOT_A_LEAD)
    return db.scalars(q.order_by(Lead.updated_at.desc())).all()


@router.patch("/{lead_id}", response_model=LeadOut)
def update_lead(lead_id: str, body: LeadUpdate, user_id: str = Depends(current_user_id),
                db: Session = Depends(get_db), clock: Callable[[], datetime] = Depends(get_clock)):
    lead = _owned(db, lead_id, user_id)
    now = clock()
    if body.stage is not None and body.stage != lead.stage:
        if body.stage not in {s.value for s in LeadStage}:
            raise HTTPException(400, "unknown stage")
        if body.stage == LeadStage.BOOKED:
            raise HTTPException(400, "use POST /leads/{id}/book to record the booking details")
        log_event(db, user_id, "stage_changed", thread_id=lead.thread_id, lead_id=lead.id,
                  data={"from": lead.stage, "to": body.stage, "by": "dj"}, at=now)
        lead.stage = body.stage
        if lead.suggested_stage == body.stage:
            lead.suggested_stage = None
    fields = body.model_dump(exclude_unset=True, exclude={"stage", "dismiss_suggestion"})
    for k, v in fields.items():
        setattr(lead, k, v)
    if body.dismiss_suggestion:
        lead.suggested_stage = None
    lead.updated_at = now
    db.commit()
    return lead


@router.post("/{lead_id}/book", response_model=BookingOut, status_code=201)
def book(lead_id: str, body: BookLeadIn, user_id: str = Depends(current_user_id),
         db: Session = Depends(get_db), clock: Callable[[], datetime] = Depends(get_clock)):
    lead = _owned(db, lead_id, user_id)
    if lead.stage == LeadStage.BOOKED:
        raise HTTPException(409, "lead is already booked")
    profile = db.get(DJProfile, user_id)
    try:
        booking = book_lead(db, lead, event_date=body.event_date, venue=body.venue,
                            city=body.city, fee=body.fee, currency=body.currency,
                            notes=body.notes,
                            default_currency=profile.currency if profile else "USD",
                            now=clock())
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    db.commit()
    return booking
