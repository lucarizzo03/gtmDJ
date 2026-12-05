"""Render a thread and the DJ profile as prompt text."""

from app.models import DJProfile, Lead, Thread

MAX_MESSAGES = 20
MAX_CHARS_PER_MESSAGE = 4000


def render_profile(p: DJProfile | None) -> str:
    if p is None:
        return "DJ profile: not filled in yet."
    fee = f"{p.min_fee:g} {p.currency}" if p.min_fee else "not set"
    return "\n".join([
        f"Artist name: {p.artist_name or 'unknown'}",
        f"Genres: {', '.join(p.genres) if p.genres else 'unknown'}",
        f"Home city: {p.home_city or 'unknown'}",
        f"Minimum fee: {fee}",
        f"Travel terms: {p.travel_terms or 'not set'}",
        f"Press kit / EPK: {p.epk_url or 'none'}",
        f"Links: {', '.join(p.links) if p.links else 'none'}",
        f"Availability notes: {p.availability_notes or 'none'}",
        f"Preferred tone: {p.tone or 'friendly, confident, concise'}",
        f"Email signature: {p.email_signature or '(none)'}",
    ])


def render_thread(thread: Thread, dj_name: str) -> str:
    lines = ["<conversation>", f"Channel: {thread.provider}"]
    if thread.subject:
        lines.append(f"Subject: {thread.subject}")
    msgs = thread.messages[-MAX_MESSAGES:]
    for m in msgs:
        if m.direction == "out":
            label, who = "DJ", dj_name or "DJ"
        else:
            label, who = "THEM", m.sender_name or m.sender or "unknown"
        body = m.body[:MAX_CHARS_PER_MESSAGE]
        lines.append(f"\n[{m.sent_at:%Y-%m-%d %H:%M} UTC] {label} ({who}):\n{body}")
    lines.append("</conversation>")
    return "\n".join(lines)


def render_lead(lead: Lead | None) -> str:
    if lead is None:
        return "No lead record yet."
    fields = {
        "stage": lead.stage, "event_date": lead.event_date, "venue": lead.venue,
        "city": lead.city, "fee_offered": lead.fee_offered, "currency": lead.currency,
        "set_length_minutes": lead.set_length_minutes, "open_questions": lead.open_questions,
    }
    return "\n".join(f"{k}: {v}" for k, v in fields.items() if v not in (None, [], ""))
