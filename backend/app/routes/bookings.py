from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api_schemas import BookingIn, BookingOut, BookingUpdate
from app.auth import current_user_id
from app.deps import get_clock, get_db
from app.models import Booking, BookingStatus, log_event

router = APIRouter(prefix="/bookings", tags=["bookings"])

_STATUSES = {s.value for s in BookingStatus}
_DEPOSIT = {"none", "pending", "paid"}


def _validate(status: str | None, deposit: str | None) -> None:
    if status is not None and status not in _STATUSES:
        raise HTTPException(400, "unknown booking status")
    if deposit is not None and deposit not in _DEPOSIT:
        raise HTTPException(400, "unknown deposit status")


def _owned(db: Session, booking_id: str, user_id: str) -> Booking:
    b = db.get(Booking, booking_id)
    if b is None or b.user_id != user_id:
        raise HTTPException(404, "booking not found")
    return b


@router.get("", response_model=list[BookingOut])
def list_bookings(when: str = "all", user_id: str = Depends(current_user_id),
                  db: Session = Depends(get_db), clock: Callable[[], datetime] = Depends(get_clock)):
    """when: all | upcoming | past"""
    q = select(Booking).where(Booking.user_id == user_id)
    today = clock().date()
    if when == "upcoming":
        q = q.where(Booking.event_date >= today).order_by(Booking.event_date)
    elif when == "past":
        q = q.where(Booking.event_date < today).order_by(Booking.event_date.desc())
    else:
        q = q.order_by(Booking.event_date)
    return db.scalars(q).all()


@router.post("", response_model=BookingOut, status_code=201)
def create_booking(body: BookingIn, user_id: str = Depends(current_user_id),
                   db: Session = Depends(get_db), clock: Callable[[], datetime] = Depends(get_clock)):
    """Record a gig booked outside the app (e.g. by phone)."""
    _validate(body.status, body.deposit_status)
    b = Booking(user_id=user_id, created_at=clock(), **body.model_dump())
    db.add(b)
    db.flush()
    log_event(db, user_id, "booking_created", data={"booking_id": b.id, "fee": b.fee}, at=clock())
    db.commit()
    return b


@router.patch("/{booking_id}", response_model=BookingOut)
def update_booking(booking_id: str, body: BookingUpdate, user_id: str = Depends(current_user_id),
                   db: Session = Depends(get_db)):
    b = _owned(db, booking_id, user_id)
    _validate(body.status, body.deposit_status)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(b, k, v)
    db.commit()
    return b


@router.delete("/{booking_id}", status_code=204)
def delete_booking(booking_id: str, user_id: str = Depends(current_user_id),
                   db: Session = Depends(get_db)):
    b = _owned(db, booking_id, user_id)
    db.delete(b)
    db.commit()
