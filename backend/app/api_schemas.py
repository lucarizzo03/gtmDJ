"""Request/response models for the HTTP API."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ProfileIn(BaseModel):
    artist_name: str = ""
    genres: list[str] = []
    home_city: str = ""
    min_fee: float | None = None
    currency: str = "USD"
    travel_terms: str = ""
    epk_url: str = ""
    links: list[str] = []
    availability_notes: str = ""
    tone: str = ""
    email_signature: str = ""


class ProfileOut(ProfileIn, ORM):
    user_id: str


class ConnectionOut(ORM):
    id: str
    provider: str
    handle: str
    status: str
    last_error: str | None
    last_synced_at: datetime | None
    created_at: datetime


class ContactOut(ORM):
    id: str
    handle: str
    display_name: str
    org: str
    contact_type: str


class MessageOut(ORM):
    id: str
    direction: str
    sender: str
    sender_name: str
    body: str
    sent_at: datetime


class LeadOut(ORM):
    id: str
    thread_id: str
    source: str
    category: str
    stage: str
    suggested_stage: str | None
    confidence: float
    summary: str
    event_date: date | None
    venue: str | None
    city: str | None
    fee_offered: float | None
    currency: str | None
    set_length_minutes: int | None
    open_questions: list[str]
    notes: str
    next_follow_up_at: datetime | None
    created_at: datetime
    updated_at: datetime
    contact: ContactOut | None = None


class LeadUpdate(BaseModel):
    stage: str | None = None
    event_date: date | None = None
    venue: str | None = None
    city: str | None = None
    fee_offered: float | None = None
    currency: str | None = None
    set_length_minutes: int | None = None
    notes: str | None = None
    dismiss_suggestion: bool = False


class BookLeadIn(BaseModel):
    event_date: date | None = None
    venue: str | None = None
    city: str | None = None
    fee: float | None = None
    currency: str | None = None
    notes: str = ""


class DraftOut(ORM):
    id: str
    thread_id: str
    lead_id: str | None
    kind: str
    subject: str | None
    body: str
    status: str
    created_by: str
    sent_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DraftEdit(BaseModel):
    body: str | None = None
    subject: str | None = None


class SendIn(BaseModel):
    body: str = Field(min_length=1)
    subject: str | None = None


class SendWindowOut(BaseModel):
    can_send: bool
    window: str  # always | standard | human_agent | closed
    closes_at: datetime | None = None


class ThreadSummary(BaseModel):
    id: str
    provider: str
    subject: str
    contact: ContactOut | None
    last_message_at: datetime | None
    last_message_preview: str
    last_direction: str | None
    lead: LeadOut | None
    pending_draft_id: str | None


class ThreadDetail(ThreadSummary):
    messages: list[MessageOut]
    drafts: list[DraftOut]
    send_window: SendWindowOut


class BookingIn(BaseModel):
    event_date: date
    venue: str = ""
    city: str = ""
    fee: float | None = None
    currency: str = "USD"
    deposit_status: str = "none"
    status: str = "confirmed"
    notes: str = ""


class BookingUpdate(BaseModel):
    event_date: date | None = None
    venue: str | None = None
    city: str | None = None
    fee: float | None = None
    currency: str | None = None
    deposit_status: str | None = None
    status: str | None = None
    notes: str | None = None


class BookingOut(ORM):
    id: str
    lead_id: str | None
    event_date: date
    venue: str
    city: str
    fee: float | None
    currency: str
    deposit_status: str
    status: str
    notes: str
    created_at: datetime
