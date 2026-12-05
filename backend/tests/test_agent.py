from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.agent.followup import run_follow_ups
from app.agent.llm import ClaudeLLM, LLMError
from app.agent.pipeline import process_pending, process_thread
from app.agent.schemas import DraftResult, ExtractionResult, TriageResult
from app.agent.stage import apply_stage_suggestion
from app.ingest import ingest_messages
from app.models import (
    ActivityEvent,
    Contact,
    DJProfile,
    Draft,
    DraftStatus,
    Lead,
    LeadStage,
    Message,
    Thread,
)
from tests.conftest import NOW, FakeLLM, add_account, add_thread, default_extraction, nmsg


# --- ingest --------------------------------------------------------------------
def test_ingest_creates_contact_thread_messages_and_dedupes(db, cipher):
    acc = add_account(db, cipher)
    touched = ingest_messages(db, acc, [nmsg(1), nmsg(2, at=NOW - timedelta(hours=1))])
    db.commit()
    assert len(touched) == 1
    t = db.get(Thread, touched[0])
    assert t.needs_agent and t.subject == "Booking: Jan 17"
    assert t.last_inbound_at == NOW - timedelta(hours=1)
    assert db.scalar(select(Contact)).handle == "maya@nightshift.com"
    # Re-ingesting the same messages adds nothing and doesn't re-trigger the agent.
    t.needs_agent = False
    assert ingest_messages(db, acc, [nmsg(1), nmsg(2)]) == []
    assert len(db.scalars(select(Message)).all()) == 2


def test_ingest_outbound_only_does_not_trigger_agent(db, cipher):
    acc = add_account(db, cipher)
    assert ingest_messages(db, acc, [nmsg(1, direction="out")]) == []
    t = db.scalar(select(Thread))
    assert not t.needs_agent and t.last_inbound_at is None


def test_ingest_logs_activity(db, cipher):
    acc = add_account(db, cipher)
    ingest_messages(db, acc, [nmsg(1), nmsg(2, direction="out", at=NOW)])
    kinds = sorted(e.kind for e in db.scalars(select(ActivityEvent)))
    assert kinds == ["message_received", "message_sent"]


# --- pipeline ------------------------------------------------------------------
def test_booking_inquiry_becomes_lead_with_details_and_pending_draft(db, cipher, llm):
    acc = add_account(db, cipher)
    db.add(DJProfile(user_id="user-a", artist_name="DJ Nova", min_fee=600))
    t = add_thread(db, acc)
    r = process_thread(db, llm, t.id, NOW)
    db.commit()

    assert r.created_lead and r.draft_id and r.error is None
    lead = db.get(Lead, r.lead_id)
    assert lead.stage == LeadStage.QUALIFYING  # agent may advance early stages
    assert lead.category == "booking_inquiry"
    assert (lead.event_date, lead.venue, lead.city) == (date(2027, 1, 17), "Warehouse 9", "Brooklyn")
    assert (lead.fee_offered, lead.set_length_minutes) == (800.0, 120)
    assert lead.contact.org == "Night Shift" and lead.contact.contact_type == "promoter"

    draft = db.get(Draft, r.draft_id)
    assert draft.status == DraftStatus.PENDING and draft.created_by == "agent"
    assert draft.body == draft.original_body
    assert not db.get(Thread, t.id).needs_agent
    assert llm.schemas_called() == [TriageResult, ExtractionResult, DraftResult]
    draft_prompt = llm.calls[-1]["prompt"]
    assert "DJ Nova" in draft_prompt and "Minimum fee: 600" in draft_prompt
    assert "<conversation>" in draft_prompt


def test_spam_is_not_a_lead_and_gets_no_draft(db, cipher):
    llm = FakeLLM(responses={TriageResult: TriageResult(category="spam", confidence=0.99,
                                                        reason="promo service")})
    t = add_thread(db, add_account(db, cipher))
    r = process_thread(db, llm, t.id, NOW)
    assert db.get(Lead, r.lead_id).stage == LeadStage.NOT_A_LEAD
    assert r.draft_id is None
    assert llm.schemas_called() == [TriageResult]


def test_low_confidence_booking_is_not_a_lead(db, cipher):
    llm = FakeLLM(responses={TriageResult: TriageResult(category="booking_inquiry",
                                                        confidence=0.3, reason="unclear")})
    t = add_thread(db, add_account(db, cipher))
    r = process_thread(db, llm, t.id, NOW)
    assert db.get(Lead, r.lead_id).stage == LeadStage.NOT_A_LEAD


def test_existing_lead_is_updated_without_retriage_and_nulls_dont_erase(db, cipher, llm):
    t = add_thread(db, add_account(db, cipher))
    first = process_thread(db, llm, t.id, NOW)
    llm.responses[ExtractionResult] = default_extraction(venue=None, fee_offered=1000.0,
                                                         suggested_stage="negotiating")
    llm.calls.clear()
    process_thread(db, llm, t.id, NOW)
    lead = db.get(Lead, first.lead_id)
    assert lead.venue == "Warehouse 9" and lead.fee_offered == 1000.0
    assert lead.stage == LeadStage.NEGOTIATING
    assert TriageResult not in llm.schemas_called()


def test_new_draft_supersedes_pending_but_respects_edited(db, cipher, llm):
    t = add_thread(db, add_account(db, cipher))
    first = process_thread(db, llm, t.id, NOW)
    second = process_thread(db, llm, t.id, NOW)
    assert db.get(Draft, first.draft_id).status == DraftStatus.SUPERSEDED
    assert db.get(Draft, second.draft_id).status == DraftStatus.PENDING

    db.get(Draft, second.draft_id).status = DraftStatus.EDITED
    third = process_thread(db, llm, t.id, NOW)
    assert third.draft_id is None  # the DJ's work-in-progress is never replaced
    assert db.get(Draft, second.draft_id).status == DraftStatus.EDITED


def test_no_draft_when_dj_already_replied(db, cipher, llm):
    acc = add_account(db, cipher)
    t = add_thread(db, acc, messages=[
        ("in", "Book you Jan 17?", NOW - timedelta(hours=3)),
        ("out", "Yes! Send details", NOW - timedelta(hours=1)),
    ])
    assert process_thread(db, llm, t.id, NOW).draft_id is None


def test_llm_failure_is_logged_and_thread_cleared(db, cipher):
    llm = FakeLLM(responses={TriageResult: LLMError("refused")})
    t = add_thread(db, add_account(db, cipher))
    r = process_thread(db, llm, t.id, NOW)
    assert r.error == "refused"
    assert db.scalar(select(ActivityEvent).where(ActivityEvent.kind == "agent_error"))
    assert not db.get(Thread, t.id).needs_agent


def test_process_pending_only_touches_flagged_threads_of_user(db, cipher, llm):
    a = add_thread(db, add_account(db, cipher))
    b_acc = add_account(db, cipher, user_id="user-b", external_id="b@example.com")
    b = add_thread(db, b_acc, external_thread_id="tb", counterpart="x@y.com")
    a.needs_agent = b.needs_agent = True
    db.commit()
    results = process_pending(db, llm, "user-a", NOW)
    assert [r.thread_id for r in results] == [a.id]
    assert db.get(Thread, b.id).needs_agent


# --- stage rules -----------------------------------------------------------------
@pytest.mark.parametrize("current,suggestion,stage,suggested", [
    ("new", "qualifying", "qualifying", None),
    ("negotiating", "qualifying", "negotiating", None),  # never moves backward
    ("negotiating", "booked", "negotiating", "booked"),  # booked needs DJ confirmation
    ("qualifying", "lost", "qualifying", "lost"),
    ("booked", "negotiating", "booked", None),  # closed leads are left alone
    ("new", None, "new", None),
])
def test_stage_suggestions(current, suggestion, stage, suggested):
    lead = Lead(stage=current, suggested_stage=None)
    apply_stage_suggestion(lead, suggestion)
    assert (lead.stage, lead.suggested_stage) == (stage, suggested)


# --- follow-ups ---------------------------------------------------------------
def test_follow_up_drafted_for_quiet_lead_where_dj_spoke_last(db, cipher, llm):
    acc = add_account(db, cipher)
    t = add_thread(db, acc, messages=[
        ("in", "Book you?", NOW - timedelta(days=7)),
        ("out", "Sure, what's the fee?", NOW - timedelta(days=5)),
    ])
    db.add(Lead(user_id="user-a", thread_id=t.id, source="gmail", stage=LeadStage.QUALIFYING))
    db.commit()
    created = run_follow_ups(db, llm, NOW, after_days=4)
    assert len(created) == 1
    d = db.get(Draft, created[0])
    assert d.kind == "follow_up" and d.status == DraftStatus.PENDING
    assert "has not heard back" in llm.calls[-1]["prompt"]
    # Running again does not stack another follow-up.
    assert run_follow_ups(db, llm, NOW, after_days=4) == []


def test_no_follow_up_when_waiting_on_dj_or_recent_or_closed(db, cipher, llm):
    acc = add_account(db, cipher)
    waiting_on_dj = add_thread(db, acc, external_thread_id="t1",
                               messages=[("in", "hi?", NOW - timedelta(days=6))])
    recent = add_thread(db, acc, external_thread_id="t2", counterpart="b@x.com",
                        messages=[("out", "hey", NOW - timedelta(days=1))])
    closed = add_thread(db, acc, external_thread_id="t3", counterpart="c@x.com",
                        messages=[("out", "hey", NOW - timedelta(days=9))])
    for t, stage in ((waiting_on_dj, "new"), (recent, "qualifying"), (closed, "lost")):
        db.add(Lead(user_id="user-a", thread_id=t.id, source="gmail", stage=stage))
    db.commit()
    assert run_follow_ups(db, llm, NOW, after_days=4) == []


# --- Claude client wrapper (no network: fake SDK client) -----------------------
class FakeSDK:
    def __init__(self, response):
        self.kwargs = None
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))
        self.response = response

    def _parse(self, **kwargs):
        self.kwargs = kwargs
        return self.response


def test_claude_llm_request_shape():
    out = TriageResult(category="fan", confidence=0.8, reason="r")
    sdk = FakeSDK(SimpleNamespace(stop_reason="end_turn", parsed_output=out))
    result = ClaudeLLM(client=sdk).parse(system="sys", prompt="p", schema=TriageResult,
                                         effort="low")
    assert result is out
    k = sdk.kwargs
    assert k["model"] == "claude-opus-5-5"
    assert k["output_format"] is TriageResult
    assert k["thinking"] == {"type": "adaptive"}
    assert k["output_config"] == {"effort": "low"}
    assert k["fallbacks"] == "default"
    assert k["messages"] == [{"role": "user", "content": "p"}]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_claude_llm_raises_on_unusable_response(stop):
    sdk = FakeSDK(SimpleNamespace(stop_reason=stop, parsed_output=None))
    with pytest.raises(LLMError):
        ClaudeLLM(client=sdk).parse(system="s", prompt="p", schema=TriageResult)
