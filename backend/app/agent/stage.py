"""Pipeline stage rules. The agent may move a lead forward through early stages, but
`booked` and `lost` are only ever suggestions the DJ confirms."""

from app.models import ACTIVE_STAGES, Lead, LeadStage

_ORDER = [LeadStage.NEW, LeadStage.QUALIFYING, LeadStage.NEGOTIATING]
_CONFIRM_ONLY = {LeadStage.BOOKED, LeadStage.LOST}


def apply_stage_suggestion(lead: Lead, suggestion: str | None) -> str | None:
    """Apply a suggestion; return the new stage if it changed."""
    if suggestion is None or lead.stage not in ACTIVE_STAGES:
        return None
    if suggestion in _CONFIRM_ONLY:
        lead.suggested_stage = suggestion
        return None
    if suggestion in _ORDER and _ORDER.index(suggestion) > _ORDER.index(lead.stage):
        lead.stage = suggestion
        if lead.suggested_stage == suggestion:
            lead.suggested_stage = None
        return suggestion
    return None
