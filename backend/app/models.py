"""Database models. Every user-owned row carries user_id (the Supabase auth uid)."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, UTCDateTime, utcnow


def new_id() -> str:
    return str(uuid.uuid4())


class Provider(StrEnum):
    GMAIL = "gmail"
    INSTAGRAM = "instagram"


class Direction(StrEnum):
    IN = "in"
    OUT = "out"


class LeadCategory(StrEnum):
    BOOKING_INQUIRY = "booking_inquiry"
    PROMOTER_OUTREACH = "promoter_outreach"
    VENUE_OUTREACH = "venue_outreach"
    COLLAB = "collab"
    PRESS = "press"
    FAN = "fan"
    SPAM = "spam"
    OTHER = "other"


# Categories that are worth pursuing as gigs.
LEAD_CATEGORIES = {
    LeadCategory.BOOKING_INQUIRY,
    LeadCategory.PROMOTER_OUTREACH,
    LeadCategory.VENUE_OUTREACH,
}


class LeadStage(StrEnum):
    NEW = "new"
    QUALIFYING = "qualifying"
    NEGOTIATING = "negotiating"
    BOOKED = "booked"
    COMPLETED = "completed"
    LOST = "lost"
    NOT_A_LEAD = "not_a_lead"


ACTIVE_STAGES = {LeadStage.NEW, LeadStage.QUALIFYING, LeadStage.NEGOTIATING}


class DraftStatus(StrEnum):
    PENDING = "pending"
    EDITED = "edited"
    SENDING = "sending"
    SENT = "sent"
    DISCARDED = "discarded"
    SUPERSEDED = "superseded"


SENDABLE_DRAFT_STATUSES = {DraftStatus.PENDING, DraftStatus.EDITED}


class DraftKind(StrEnum):
    REPLY = "reply"
    FOLLOW_UP = "follow_up"


class BookingStatus(StrEnum):
    CONFIRMED = "confirmed"
    PLAYED = "played"
    CANCELLED = "cancelled"


class DJProfile(Base):
    __tablename__ = "dj_profiles"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    artist_name: Mapped[str] = mapped_column(String(200), default="")
    genres: Mapped[list] = mapped_column(JSON, default=list)
    home_city: Mapped[str] = mapped_column(String(200), default="")
    min_fee: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    travel_terms: Mapped[str] = mapped_column(Text, default="")
    epk_url: Mapped[str] = mapped_column(String(500), default="")
    links: Mapped[list] = mapped_column(JSON, default=list)
    availability_notes: Mapped[str] = mapped_column(Text, default="")
    tone: Mapped[str] = mapped_column(Text, default="")
    email_signature: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class ConnectedAccount(Base):
    __tablename__ = "connected_accounts"
    __table_args__ = (UniqueConstraint("user_id", "provider", "external_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str] = mapped_column(String(255), index=True)
    handle: Mapped[str] = mapped_column(String(255), default="")
    access_token_enc: Mapped[str] = mapped_column(Text)
    refresh_token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    scopes: Mapped[str] = mapped_column(Text, default="")
    sync_cursor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active")  # active | error | disconnected
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Contact(Base):
    __tablename__ = "contacts"
    __table_args__ = (UniqueConstraint("user_id", "provider", "handle"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    handle: Mapped[str] = mapped_column(String(255))  # email address or IG scoped id
    display_name: Mapped[str] = mapped_column(String(255), default="")
    org: Mapped[str] = mapped_column(String(255), default="")
    contact_type: Mapped[str] = mapped_column(String(32), default="unknown")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Thread(Base):
    __tablename__ = "threads"
    __table_args__ = (UniqueConstraint("account_id", "external_thread_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("connected_accounts.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(32))
    external_thread_id: Mapped[str] = mapped_column(String(255))
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id"), nullable=True)
    subject: Mapped[str] = mapped_column(String(500), default="")
    last_message_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_inbound_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    needs_agent: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    contact: Mapped[Contact | None] = relationship()
    account: Mapped[ConnectedAccount] = relationship()
    messages: Mapped[list["Message"]] = relationship(
        back_populates="thread", order_by="Message.sent_at", cascade="all, delete-orphan"
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("thread_id", "external_message_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    thread_id: Mapped[str] = mapped_column(ForeignKey("threads.id", ondelete="CASCADE"), index=True)
    external_message_id: Mapped[str] = mapped_column(String(255))
    direction: Mapped[str] = mapped_column(String(8))
    sender: Mapped[str] = mapped_column(String(255), default="")
    sender_name: Mapped[str] = mapped_column(String(255), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    sent_at: Mapped[datetime] = mapped_column(UTCDateTime)
    rfc822_message_id: Mapped[str | None] = mapped_column(String(500), nullable=True)

    thread: Mapped[Thread] = relationship(back_populates="messages")


class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    thread_id: Mapped[str] = mapped_column(
        ForeignKey("threads.id", ondelete="CASCADE"), unique=True
    )
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id"), nullable=True)
    source: Mapped[str] = mapped_column(String(32))  # provider
    category: Mapped[str] = mapped_column(String(32), default=LeadCategory.OTHER)
    stage: Mapped[str] = mapped_column(String(32), default=LeadStage.NEW)
    suggested_stage: Mapped[str | None] = mapped_column(String(32), nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    summary: Mapped[str] = mapped_column(Text, default="")
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    venue: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(255), nullable=True)
    fee_offered: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    set_length_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    open_questions: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    next_follow_up_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    thread: Mapped[Thread] = relationship()
    contact: Mapped[Contact | None] = relationship()


class Draft(Base):
    __tablename__ = "drafts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    thread_id: Mapped[str] = mapped_column(ForeignKey("threads.id", ondelete="CASCADE"), index=True)
    lead_id: Mapped[str | None] = mapped_column(ForeignKey("leads.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(16), default=DraftKind.REPLY)
    subject: Mapped[str | None] = mapped_column(String(500), nullable=True)
    body: Mapped[str] = mapped_column(Text)
    original_body: Mapped[str] = mapped_column(Text, default="")  # as the agent wrote it
    status: Mapped[str] = mapped_column(String(16), default=DraftStatus.PENDING)
    created_by: Mapped[str] = mapped_column(String(16), default="agent")
    external_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    thread: Mapped[Thread] = relationship()


class Booking(Base):
    __tablename__ = "bookings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    lead_id: Mapped[str | None] = mapped_column(ForeignKey("leads.id"), nullable=True)
    event_date: Mapped[date] = mapped_column(Date)
    venue: Mapped[str] = mapped_column(String(255), default="")
    city: Mapped[str] = mapped_column(String(255), default="")
    fee: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    deposit_status: Mapped[str] = mapped_column(String(16), default="none")  # none|pending|paid
    status: Mapped[str] = mapped_column(String(16), default=BookingStatus.CONFIRMED)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ActivityEvent(Base):
    __tablename__ = "activity_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    thread_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lead_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


def log_event(db, user_id: str, kind: str, *, thread_id=None, lead_id=None, data=None, at=None):
    ev = ActivityEvent(
        user_id=user_id,
        kind=kind,
        thread_id=thread_id,
        lead_id=lead_id,
        data=data or {},
        created_at=at or utcnow(),
    )
    db.add(ev)
    return ev
