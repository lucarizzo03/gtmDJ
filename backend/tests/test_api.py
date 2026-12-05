import hashlib
import hmac
import json
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

from sqlalchemy import select

from app.connectors.base import TokenBundle
from app.models import Booking, ConnectedAccount, Lead, LeadStage, Thread
from tests.conftest import NOW, add_account, add_thread, auth


# --- profile ---------------------------------------------------------------------
def test_profile_upsert_and_isolation(client):
    body = {"artist_name": "DJ Nova", "genres": ["techno", "house"], "min_fee": 500,
            "epk_url": "https://nova.example/epk"}
    r = client.put("/me/profile", json=body, headers=auth())
    assert r.status_code == 200 and r.json()["genres"] == ["techno", "house"]
    assert client.get("/me/profile", headers=auth()).json()["artist_name"] == "DJ Nova"
    assert client.get("/me/profile", headers=auth("user-b")).json()["artist_name"] == ""


# --- connections / OAuth ---------------------------------------------------------
def test_oauth_start_and_callback_stores_encrypted_tokens(client, db, connectors, cipher):
    connectors["gmail"].exchange_result = TokenBundle(
        access_token="at", refresh_token="rt", external_id="dj@example.com",
        handle="dj@example.com", expires_at=NOW + timedelta(hours=1))
    url = client.get("/connections/gmail/start", headers=auth()).json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]

    r = client.get(f"/connections/gmail/callback?code=abc&state={state}", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "http://frontend.test/connections?connected=gmail"
    acc = db.scalar(select(ConnectedAccount))
    assert acc.user_id == "user-a" and acc.access_token_enc != "at"
    assert cipher.decrypt(acc.access_token_enc) == "at"
    assert cipher.decrypt(acc.refresh_token_enc) == "rt"

    listed = client.get("/connections", headers=auth()).json()
    assert [c["handle"] for c in listed] == ["dj@example.com"]
    assert "access_token_enc" not in listed[0]
    assert client.get("/connections", headers=auth("user-b")).json() == []


def test_oauth_callback_rejects_bad_state_and_provider_mismatch(client, connectors):
    assert client.get("/connections/gmail/callback?code=x&state=forged").status_code == 400
    url = client.get("/connections/instagram/start", headers=auth()).json()["url"]
    ig_state = parse_qs(urlparse(url).query)["state"][0]
    r = client.get(f"/connections/gmail/callback?code=x&state={ig_state}")
    assert r.status_code == 400


def test_oauth_callback_user_denied(client):
    url = client.get("/connections/gmail/start", headers=auth()).json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    r = client.get(f"/connections/gmail/callback?error=access_denied&state={state}",
                   follow_redirects=False)
    assert r.headers["location"].endswith("?error=gmail")


def test_unknown_provider_404(client):
    assert client.get("/connections/tiktok/start", headers=auth()).status_code == 404


def test_disconnect_wipes_tokens(client, db, cipher):
    acc = add_account(db, cipher)
    assert client.delete(f"/connections/{acc.id}", headers=auth("user-b")).status_code == 404
    assert client.delete(f"/connections/{acc.id}", headers=auth()).status_code == 204
    db.expire_all()
    acc = db.get(ConnectedAccount, acc.id)
    assert acc.status == "disconnected" and acc.access_token_enc == ""
    assert acc.refresh_token_enc is None
    assert client.get("/connections", headers=auth()).json() == []


def test_manual_sync_runs_agent(client, db, cipher, connectors):
    from app.connectors.base import SyncResult
    from tests.conftest import nmsg

    acc = add_account(db, cipher)
    connectors["gmail"].sync_results.append(SyncResult(messages=[nmsg(1)], cursor="9"))
    r = client.post(f"/connections/{acc.id}/sync", headers=auth())
    assert r.json() == {"status": "active", "threads_processed": 1, "drafts_created": 1}
    assert client.post(f"/connections/{acc.id}/sync", headers=auth("user-b")).status_code == 404


# --- threads ---------------------------------------------------------------------
def test_thread_views_and_detail(client, db, cipher):
    acc = add_account(db, cipher)
    lead_t = add_thread(db, acc)
    spam_t = add_thread(db, acc, external_thread_id="t2", counterpart="spam@x.com")
    db.add_all([
        Lead(user_id="user-a", thread_id=lead_t.id, source="gmail", stage="new"),
        Lead(user_id="user-a", thread_id=spam_t.id, source="gmail", stage="not_a_lead"),
    ])
    db.commit()
    ids = lambda view: [t["id"] for t in client.get(f"/threads?view={view}", headers=auth()).json()]  # noqa: E731
    assert ids("leads") == [lead_t.id]
    assert ids("needs_reply") == [lead_t.id]
    assert ids("other") == [spam_t.id]
    assert set(ids("all")) == {lead_t.id, spam_t.id}

    d = client.get(f"/threads/{lead_t.id}", headers=auth()).json()
    assert d["send_window"] == {"can_send": True, "window": "always", "closes_at": None}
    assert d["messages"][0]["direction"] == "in"
    assert d["contact"]["handle"] == "maya@nightshift.com"
    assert client.get(f"/threads/{lead_t.id}", headers=auth("user-b")).status_code == 404


def test_instagram_thread_reports_send_window(client, db, cipher):
    acc = add_account(db, cipher, provider="instagram")
    t = add_thread(db, acc, counterpart="999", external_thread_id="999",
                   messages=[("in", "yo", NOW - timedelta(days=2))])
    w = client.get(f"/threads/{t.id}", headers=auth()).json()["send_window"]
    assert w["window"] == "human_agent" and w["can_send"] is True
    t2 = add_thread(db, acc, counterpart="888", external_thread_id="888",
                    messages=[("in", "yo", NOW - timedelta(days=9))])
    w2 = client.get(f"/threads/{t2.id}", headers=auth()).json()["send_window"]
    assert w2["window"] == "closed" and w2["can_send"] is False


# --- leads + booking -------------------------------------------------------------
def _lead(db, cipher, **kw):
    t = add_thread(db, add_account(db, cipher))
    lead = Lead(user_id="user-a", thread_id=t.id, source="gmail", stage="negotiating",
                event_date=date(2027, 1, 17), venue="Warehouse 9", city="Brooklyn",
                fee_offered=800, currency="USD", suggested_stage="booked", **kw)
    db.add(lead)
    db.commit()
    return lead


def test_lead_update_and_rules(client, db, cipher):
    lead = _lead(db, cipher)
    r = client.patch(f"/leads/{lead.id}", json={"fee_offered": 900, "notes": "wants b2b"},
                     headers=auth())
    assert r.json()["fee_offered"] == 900 and r.json()["stage"] == "negotiating"
    assert client.patch(f"/leads/{lead.id}", json={"stage": "booked"},
                        headers=auth()).status_code == 400
    assert client.patch(f"/leads/{lead.id}", json={"stage": "bogus"},
                        headers=auth()).status_code == 400
    r = client.patch(f"/leads/{lead.id}", json={"dismiss_suggestion": True}, headers=auth())
    assert r.json()["suggested_stage"] is None
    assert client.patch(f"/leads/{lead.id}", json={"notes": "x"},
                        headers=auth("user-b")).status_code == 404


def test_lead_list_hides_non_leads_by_default(client, db, cipher):
    lead = _lead(db, cipher)
    lead.stage = "not_a_lead"
    db.commit()
    assert client.get("/leads", headers=auth()).json() == []
    assert len(client.get("/leads?include_non_leads=true", headers=auth()).json()) == 1


def test_book_lead_creates_booking_from_lead_details(client, db, cipher):
    lead = _lead(db, cipher)
    r = client.post(f"/leads/{lead.id}/book", json={"fee": 1000}, headers=auth())
    assert r.status_code == 201
    b = r.json()
    assert (b["event_date"], b["venue"], b["city"], b["fee"]) == (
        "2027-01-17", "Warehouse 9", "Brooklyn", 1000)
    db.expire_all()
    lead = db.get(Lead, lead.id)
    assert lead.stage == LeadStage.BOOKED and lead.suggested_stage is None
    assert client.post(f"/leads/{lead.id}/book", json={}, headers=auth()).status_code == 409


def test_book_lead_requires_a_date(client, db, cipher):
    lead = _lead(db, cipher)
    lead.event_date = None
    db.commit()
    assert client.post(f"/leads/{lead.id}/book", json={}, headers=auth()).status_code == 400
    assert db.scalar(select(Booking)) is None


# --- bookings -----------------------------------------------------------------
def test_bookings_crud_filters_and_isolation(client):
    past = client.post("/bookings", json={"event_date": "2026-11-01", "venue": "Elsewhere",
                                          "city": "Brooklyn", "fee": 400}, headers=auth())
    assert past.status_code == 201
    up = client.post("/bookings", json={"event_date": "2027-02-01", "venue": "Fabric",
                                        "city": "London", "fee": 1500, "currency": "GBP"},
                     headers=auth()).json()
    assert [b["venue"] for b in client.get("/bookings?when=upcoming", headers=auth()).json()] == ["Fabric"]
    assert [b["venue"] for b in client.get("/bookings?when=past", headers=auth()).json()] == ["Elsewhere"]
    r = client.patch(f"/bookings/{up['id']}", json={"deposit_status": "paid"}, headers=auth())
    assert r.json()["deposit_status"] == "paid"
    assert client.patch(f"/bookings/{up['id']}", json={"status": "nope"},
                        headers=auth()).status_code == 400
    assert client.get("/bookings", headers=auth("user-b")).json() == []
    assert client.delete(f"/bookings/{up['id']}", headers=auth("user-b")).status_code == 404
    assert client.delete(f"/bookings/{up['id']}", headers=auth()).status_code == 204


# --- webhook -------------------------------------------------------------------
def _signed(settings, payload):
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(settings.instagram_app_secret.encode(), body,
                               hashlib.sha256).hexdigest()
    return body, {"X-Hub-Signature-256": sig}


def test_webhook_verify_handshake(client):
    ok = client.get("/webhooks/meta?hub.mode=subscribe&hub.verify_token=verify-me&hub.challenge=42")
    assert ok.status_code == 200 and ok.text == "42"
    bad = client.get("/webhooks/meta?hub.mode=subscribe&hub.verify_token=nope&hub.challenge=42")
    assert bad.status_code == 403


def test_webhook_rejects_bad_signature(client, settings):
    body, _ = _signed(settings, {"object": "instagram", "entry": []})
    assert client.post("/webhooks/meta", content=body,
                       headers={"X-Hub-Signature-256": "sha256=deadbeef"}).status_code == 403
    assert client.post("/webhooks/meta", content=body).status_code == 403


def test_webhook_ingests_only_for_matching_account(client, db, cipher, settings):
    add_account(db, cipher, provider="instagram")
    payload = {"object": "instagram", "entry": [
        {"id": "17841400000000", "messaging": [
            {"sender": {"id": "999"}, "recipient": {"id": "17841400000000"},
             "timestamp": int(NOW.timestamp() * 1000), "message": {"mid": "m1", "text": "gig?"}}]},
        {"id": "unknown-account", "messaging": [
            {"sender": {"id": "5"}, "recipient": {"id": "unknown-account"},
             "timestamp": 1, "message": {"mid": "m2", "text": "x"}}]},
    ]}
    body, headers = _signed(settings, payload)
    assert client.post("/webhooks/meta", content=body, headers=headers).status_code == 200
    threads = db.scalars(select(Thread)).all()
    assert [t.external_thread_id for t in threads] == ["999"]
    # replaying the same event is harmless
    client.post("/webhooks/meta", content=body, headers=headers)
    assert len(client.get(f"/threads/{threads[0].id}", headers=auth()).json()["messages"]) == 1
