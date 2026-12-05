"""Structured outputs the agent asks Claude for."""

from typing import Literal

from pydantic import BaseModel, Field

Category = Literal[
    "booking_inquiry", "promoter_outreach", "venue_outreach", "collab", "press", "fan", "spam",
    "other",
]
StageSuggestion = Literal["qualifying", "negotiating", "booked", "lost"]


class TriageResult(BaseModel):
    category: Category
    confidence: float = Field(description="0 to 1")
    reason: str = Field(description="one short sentence")


class ExtractionResult(BaseModel):
    summary: str = Field(description="one-line summary of where this conversation stands")
    event_date: str | None = Field(description="ISO date YYYY-MM-DD if a specific date is known")
    venue: str | None
    city: str | None
    fee_offered: float | None = Field(description="fee offered or agreed for the DJ, number only")
    currency: str | None = Field(description="ISO currency code, e.g. USD, EUR, GBP")
    set_length_minutes: int | None
    contact_name: str | None
    contact_org: str | None = Field(description="promoter, venue, agency or brand name")
    contact_type: Literal["promoter", "venue", "agency", "brand", "artist", "fan", "unknown"]
    suggested_stage: StageSuggestion | None = Field(
        description="qualifying: details being gathered; negotiating: fee/terms under discussion; "
                    "booked: both sides clearly confirmed date and fee; lost: declined or dead"
    )
    open_questions: list[str] = Field(description="details still needed before the DJ can confirm")


class DraftResult(BaseModel):
    subject: str | None = Field(description="email subject, or null for Instagram/in-thread")
    body: str
