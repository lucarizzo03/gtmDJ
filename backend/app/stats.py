"""Career stats computed from the DJ's own data."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    ACTIVE_STAGES,
    ActivityEvent,
    Booking,
    BookingStatus,
    Lead,
    LeadStage,
    Thread,
)

REAL_LEAD_EXCLUDE = {LeadStage.NOT_A_LEAD}


def _week(d: datetime) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def response_times_hours(threads: list[Thread]) -> list[float]:
    """For each inbound message that the DJ answered, hours until the DJ's next reply.

    Consecutive inbound messages count once, from the first unanswered one.
    """
    out = []
    for t in threads:
        waiting_since = None
        for m in t.messages:
            if m.direction == "in" and waiting_since is None:
                waiting_since = m.sent_at
            elif m.direction == "out" and waiting_since is not None:
                out.append((m.sent_at - waiting_since).total_seconds() / 3600)
                waiting_since = None
    return out


def compute_stats(db: Session, user_id: str, now: datetime, weeks: int = 12) -> dict:
    leads = [lead for lead in db.scalars(select(Lead).where(Lead.user_id == user_id))
             if lead.stage not in REAL_LEAD_EXCLUDE]
    lead_threads = [lead.thread for lead in leads]
    bookings = list(db.scalars(select(Booking).where(Booking.user_id == user_id)))
    live_bookings = [b for b in bookings if b.status != BookingStatus.CANCELLED]
    events = list(db.scalars(select(ActivityEvent).where(ActivityEvent.user_id == user_id)))

    # Leads per week by source
    since = now - timedelta(weeks=weeks)
    per_week: dict[str, Counter] = defaultdict(Counter)
    for lead in leads:
        if lead.created_at >= since:
            per_week[_week(lead.created_at)][lead.source] += 1
    leads_per_week = [{"week": w, **dict(c)} for w, c in sorted(per_week.items())]

    # Response speed
    rts = response_times_hours(lead_threads)
    median_response_hours = round(median(rts), 1) if rts else None

    # Reply rate: of lead threads where the DJ sent something, how many got an answer after
    replied_to_dj = 0
    dj_reached_out = 0
    for t in lead_threads:
        outs = [m for m in t.messages if m.direction == "out"]
        if not outs:
            continue
        dj_reached_out += 1
        first_out = outs[0].sent_at
        if any(m.direction == "in" and m.sent_at > first_out for m in t.messages):
            replied_to_dj += 1
    reply_rate = round(replied_to_dj / dj_reached_out, 3) if dj_reached_out else None

    # Conversion
    booked_leads = sum(1 for lead in leads if lead.stage in (LeadStage.BOOKED, LeadStage.COMPLETED))
    decided = sum(1 for lead in leads if lead.stage not in ACTIVE_STAGES)
    conversion_rate = round(booked_leads / len(leads), 3) if leads else None

    # Bookings and money
    per_month: Counter = Counter(b.event_date.strftime("%Y-%m") for b in live_bookings)
    fees = [b.fee for b in live_bookings if b.fee is not None]
    fee_by_currency: dict[str, float] = defaultdict(float)
    for b in live_bookings:
        if b.fee is not None:
            fee_by_currency[b.currency] += b.fee
    today = now.date()
    played = [b for b in live_bookings if b.status == BookingStatus.PLAYED or b.event_date < today]
    upcoming = sorted((b for b in live_bookings if b.event_date >= today),
                      key=lambda b: b.event_date)

    # Draft usage
    sent_drafts = [e for e in events if e.kind == "draft_sent"]
    edited = sum(1 for e in sent_drafts if e.data.get("edited"))

    # Leads waiting on the DJ
    awaiting_reply = sum(
        1 for lead in leads
        if lead.stage in ACTIVE_STAGES and lead.thread.messages
        and lead.thread.messages[-1].direction == "in"
    )

    return {
        "total_leads": len(leads),
        "active_leads": sum(1 for lead in leads if lead.stage in ACTIVE_STAGES),
        "awaiting_reply": awaiting_reply,
        "leads_by_stage": dict(Counter(lead.stage for lead in leads)),
        "leads_by_source": dict(Counter(lead.source for lead in leads)),
        "leads_per_week": leads_per_week,
        "median_response_hours": median_response_hours,
        "reply_rate": reply_rate,
        "conversion_rate": conversion_rate,
        "decided_leads": decided,
        "bookings_total": len(live_bookings),
        "bookings_per_month": [{"month": m, "count": c} for m, c in sorted(per_month.items())],
        "gigs_played": len(played),
        "upcoming_gigs": len(upcoming),
        "next_gig": (
            {"date": upcoming[0].event_date.isoformat(), "venue": upcoming[0].venue,
             "city": upcoming[0].city} if upcoming else None
        ),
        "fee_total_by_currency": {k: round(v, 2) for k, v in fee_by_currency.items()},
        "average_fee": round(sum(fees) / len(fees), 2) if fees else None,
        "cities_played": sorted({b.city for b in played if b.city}),
        "venues_played": sorted({b.venue for b in played if b.venue}),
        "drafts_sent": len(sent_drafts),
        "drafts_edited_before_send": edited,
    }
