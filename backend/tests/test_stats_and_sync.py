from datetime import date, timedelta

import pytest

from app.connectors.base import AuthExpiredError, ConnectorError, SyncResult, TokenBundle
from app.models import ActivityEvent, Booking, ConnectedAccount, Lead
from app.services.sync import sync_account
from app.services.tokens import account_ref
from app.stats import compute_stats, response_times_hours
from tests.conftest import NOW, add_account, add_thread, auth, nmsg


# --- stats ------------------------------------------------------------------------
@pytest.fixture
def seeded(db, cipher):
    gmail = add_account(db, cipher)
    ig = add_account(db, cipher, provider="instagram")
    # Gmail lead: inbound, DJ replied 2h later, they replied back -> booked
    t1 = add_thread(db, gmail, messages=[
        ("in", "book you?", NOW - timedelta(days=10)),
        ("out", "yes", NOW - timedelta(days=10) + timedelta(hours=2)),
        ("in", "great, $800 ok", NOW - timedelta(days=9)),
        ("out", "deal", NOW - timedelta(days=9) + timedelta(hours=4)),
    ])
    # IG lead: inbound, waiting on the DJ
    t2 = add_thread(db, ig, external_thread_id="999", counterpart="999",
                    messages=[("in", "play our party?", NOW - timedelta(hours=5))])
    # IG lead: DJ replied (6h), never heard back -> lost
    t3 = add_thread(db, ig, external_thread_id="888", counterpart="888", messages=[
        ("in", "gig?", NOW - timedelta(days=20)),
        ("out", "sure, fee?", NOW - timedelta(days=20) + timedelta(hours=6)),
    ])
    # spam
    t4 = add_thread(db, gmail, external_thread_id="t4", counterpart="spam@x.com")
    db.add_all([
        Lead(user_id="user-a", thread_id=t1.id, source="gmail", stage="booked",
             created_at=NOW - timedelta(days=10)),
        Lead(user_id="user-a", thread_id=t2.id, source="instagram", stage="new",
             created_at=NOW - timedelta(hours=5)),
        Lead(user_id="user-a", thread_id=t3.id, source="instagram", stage="lost",
             created_at=NOW - timedelta(days=20)),
        Lead(user_id="user-a", thread_id=t4.id, source="gmail", stage="not_a_lead"),
        Booking(user_id="user-a", event_date=date(2026, 11, 20), venue="Elsewhere",
                city="Brooklyn", fee=500, currency="USD"),
        Booking(user_id="user-a", event_date=date(2027, 1, 17), venue="Warehouse 9",
                city="Brooklyn", fee=800, currency="USD"),
        Booking(user_id="user-a", event_date=date(2026, 12, 20), venue="Gone",
                city="Paris", fee=999, currency="EUR", status="cancelled"),
        ActivityEvent(user_id="user-a", kind="draft_sent", data={"edited": True}),
        ActivityEvent(user_id="user-a", kind="draft_sent", data={"edited": False}),
        Booking(user_id="user-b", event_date=date(2026, 11, 1), venue="Other DJ", fee=5000),
    ])
    db.commit()


def test_compute_stats(db, seeded):
    s = compute_stats(db, "user-a", NOW)
    assert s["total_leads"] == 3  # spam excluded
    assert s["active_leads"] == 1 and s["awaiting_reply"] == 1
    assert s["leads_by_source"] == {"gmail": 1, "instagram": 2}
    assert s["leads_by_stage"] == {"booked": 1, "new": 1, "lost": 1}
    assert s["median_response_hours"] == 4.0  # responses: 2h, 4h, 6h
    assert s["reply_rate"] == 0.5  # t1 replied after DJ, t3 did not
    assert s["conversion_rate"] == round(1 / 3, 3)
    assert s["bookings_total"] == 2  # cancelled excluded, other user excluded
    assert s["gigs_played"] == 1 and s["upcoming_gigs"] == 1
    assert s["next_gig"] == {"date": "2027-01-17", "venue": "Warehouse 9", "city": "Brooklyn"}
    assert s["fee_total_by_currency"] == {"USD": 1300}
    assert s["average_fee"] == 650
    assert s["cities_played"] == ["Brooklyn"] and s["venues_played"] == ["Elsewhere"]
    assert (s["drafts_sent"], s["drafts_edited_before_send"]) == (2, 1)
    assert sum(sum(v for k, v in w.items() if k != "week") for w in s["leads_per_week"]) == 3


def test_stats_empty_account(db):
    s = compute_stats(db, "nobody", NOW)
    assert s["total_leads"] == 0 and s["conversion_rate"] is None
    assert s["median_response_hours"] is None and s["next_gig"] is None


def test_stats_endpoint_is_per_user(client, seeded):
    assert client.get("/stats", headers=auth()).json()["bookings_total"] == 2
    assert client.get("/stats", headers=auth("user-b")).json()["bookings_total"] == 1


def test_response_times_count_unanswered_run_from_first_message(db, cipher):
    t = add_thread(db, add_account(db, cipher), messages=[
        ("in", "a", NOW - timedelta(hours=10)),
        ("in", "b", NOW - timedelta(hours=8)),
        ("out", "c", NOW - timedelta(hours=7)),
        ("in", "d", NOW - timedelta(hours=1)),  # unanswered: not counted
    ])
    assert response_times_hours([t]) == [3.0]


# --- sync service & tokens ------------------------------------------------------
def test_sync_success_updates_cursor_and_status(db, cipher, llm, connectors):
    acc = add_account(db, cipher)
    acc.status, acc.last_error = "error", "old"
    connectors["gmail"].sync_results.append(SyncResult(messages=[nmsg(1)], cursor="50"))
    sync_account(db, acc, connectors["gmail"], cipher, llm, NOW)
    assert (acc.sync_cursor, acc.status, acc.last_error, acc.last_synced_at) == (
        "50", "active", None, NOW)
    assert connectors["gmail"].fetch_calls[0][1] is None


def test_sync_auth_failure_flags_account_and_keeps_cursor(db, cipher, llm, connectors):
    acc = add_account(db, cipher)
    acc.sync_cursor = "10"

    def boom(account, cursor):
        raise AuthExpiredError("nope")

    connectors["gmail"].fetch_messages = boom
    assert sync_account(db, acc, connectors["gmail"], cipher, llm, NOW) == []
    assert acc.status == "error" and acc.sync_cursor == "10"


def test_sync_provider_error_keeps_account_active(db, cipher, llm, connectors):
    acc = add_account(db, cipher)

    def boom(account, cursor):
        raise ConnectorError("503")

    connectors["gmail"].fetch_messages = boom
    sync_account(db, acc, connectors["gmail"], cipher, llm, NOW)
    assert acc.status == "active" and acc.last_error == "503"


def test_sync_skips_disconnected(db, cipher, llm, connectors):
    acc = add_account(db, cipher)
    acc.status = "disconnected"
    assert sync_account(db, acc, connectors["gmail"], cipher, llm, NOW) == []
    assert connectors["gmail"].fetch_calls == []


def test_token_not_refreshed_when_fresh(db, cipher, connectors):
    acc = add_account(db, cipher, expires_at=NOW + timedelta(hours=1))
    assert account_ref(db, acc, connectors["gmail"], cipher, NOW).access_token == "access-token"
    assert connectors["gmail"].refresh_calls == 0


def test_instagram_token_refreshed_a_week_before_expiry(db, cipher, connectors):
    acc = add_account(db, cipher, provider="instagram", expires_at=NOW + timedelta(days=5))
    connectors["instagram"].refresh_result = TokenBundle(
        access_token="ig-new", external_id="", handle="", expires_at=NOW + timedelta(days=60))
    assert account_ref(db, acc, connectors["instagram"], cipher, NOW).access_token == "ig-new"
    assert acc.token_expires_at == NOW + timedelta(days=60)


def test_failed_refresh_marks_account(db, cipher, connectors):
    acc = add_account(db, cipher, expires_at=NOW)

    def boom(refresh_token, access_token):
        raise AuthExpiredError("revoked")

    connectors["gmail"].refresh = boom
    with pytest.raises(AuthExpiredError):
        account_ref(db, acc, connectors["gmail"], cipher, NOW)
    assert db.get(ConnectedAccount, acc.id).status == "error"
