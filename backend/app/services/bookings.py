from datetime import date, datetime

from sqlalchemy.orm import Session

from app.models import Booking, BookingStatus, Lead, LeadStage, log_event


def book_lead(db: Session, lead: Lead, *, event_date: date | None, venue: str | None,
              city: str | None, fee: float | None, currency: str | None, notes: str,
              default_currency: str, now: datetime) -> Booking:
    """The DJ confirms a lead is booked: create the booking and close the lead as booked."""
    event_date = event_date or lead.event_date
    if event_date is None:
        raise ValueError("an event date is required to record a booking")
    booking = Booking(
        user_id=lead.user_id,
        lead_id=lead.id,
        event_date=event_date,
        venue=venue or lead.venue or "",
        city=city or lead.city or "",
        fee=fee if fee is not None else lead.fee_offered,
        currency=currency or lead.currency or default_currency,
        status=BookingStatus.CONFIRMED,
        notes=notes,
        created_at=now,
    )
    db.add(booking)
    old = lead.stage
    lead.stage = LeadStage.BOOKED
    lead.suggested_stage = None
    lead.event_date = event_date
    lead.updated_at = now
    db.flush()
    log_event(db, lead.user_id, "stage_changed", thread_id=lead.thread_id, lead_id=lead.id,
              data={"from": old, "to": "booked", "by": "dj"}, at=now)
    log_event(db, lead.user_id, "booking_created", thread_id=lead.thread_id, lead_id=lead.id,
              data={"booking_id": booking.id, "fee": booking.fee}, at=now)
    return booking
