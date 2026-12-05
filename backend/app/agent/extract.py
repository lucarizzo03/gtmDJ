from datetime import date

from app.agent.context import render_lead, render_thread
from app.agent.llm import LLM
from app.agent.prompts import EXTRACT_SYSTEM
from app.agent.schemas import ExtractionResult
from app.models import Contact, Lead, Thread


def extract_details(llm: LLM, thread: Thread, lead: Lead, dj_name: str) -> ExtractionResult:
    prompt = (
        f"Current lead record:\n{render_lead(lead)}\n\n{render_thread(thread, dj_name)}\n\n"
        "Extract the booking details as they stand now."
    )
    return llm.parse(system=EXTRACT_SYSTEM, prompt=prompt, schema=ExtractionResult,
                     effort="medium", max_tokens=4000)


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def apply_extraction(lead: Lead, contact: Contact | None, x: ExtractionResult) -> None:
    """Merge extracted fields into the lead. Known values are never erased by a null."""
    lead.summary = x.summary or lead.summary
    if (d := _parse_date(x.event_date)) is not None:
        lead.event_date = d
    for attr in ("venue", "city", "fee_offered", "currency", "set_length_minutes"):
        value = getattr(x, attr)
        if value not in (None, ""):
            setattr(lead, attr, value)
    lead.open_questions = list(x.open_questions)
    if contact is not None:
        if x.contact_name and not contact.display_name:
            contact.display_name = x.contact_name
        if x.contact_org and not contact.org:
            contact.org = x.contact_org
        if x.contact_type != "unknown":
            contact.contact_type = x.contact_type
