from datetime import timedelta

from sqlalchemy import select

from app.connectors.base import AuthExpiredError, ConnectorError, SendNotAllowedError
from app.models import ActivityEvent, ConnectedAccount, Draft, Lead, LeadStage, Message
from tests.conftest import NOW, add_account, add_thread, auth


def make_draft(db, thread, *, user_id="user-a", status="pending", body="Agent draft"):
    d = Draft(user_id=user_id, thread_id=thread.id, body=body, original_body=body, status=status,
              subject=None)
    db.add(d)
    db.commit()
    return d


def test_edit_then_send_sends_exactly_the_dj_text(client, db, cipher, connectors):
    t = add_thread(db, add_account(db, cipher))
    d = make_draft(db, t)
    r = client.patch(f"/drafts/{d.id}", json={"body": "DJ's edit"}, headers=auth())
    assert r.status_code == 200 and r.json()["status"] == "edited"

    r = client.post(f"/drafts/{d.id}/send", json={"body": "DJ's final text"}, headers=auth())
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "sent" and r.json()["body"] == "DJ's final text"

    sends = connectors["gmail"].sends
    assert len(sends) == 1 and sends[0]["body"] == "DJ's final text"
    reply = sends[0]["reply"]
    assert reply.external_thread_id == "t1"
    assert reply.counterpart_handle == "maya@nightshift.com"
    assert reply.last_rfc822_message_id == "<t1-0@x>"
    assert sends[0]["account"].access_token == "access-token"  # decrypted for the call only

    out = db.scalars(select(Message).where(Message.direction == "out")).all()
    assert [m.body for m in out] == ["DJ's final text"]
    ev = db.scalar(select(ActivityEvent).where(ActivityEvent.kind == "draft_sent"))
    assert ev.data["edited"] is True


def test_send_is_idempotent(client, db, cipher, connectors):
    t = add_thread(db, add_account(db, cipher))
    d = make_draft(db, t)
    for _ in range(3):
        r = client.post(f"/drafts/{d.id}/send", json={"body": "hi"}, headers=auth())
        assert r.status_code == 200
    assert len(connectors["gmail"].sends) == 1


def test_cannot_send_discarded_or_in_flight_draft(client, db, cipher, connectors):
    t = add_thread(db, add_account(db, cipher))
    for status in ("discarded", "superseded", "sending"):
        d = make_draft(db, t, status=status)
        r = client.post(f"/drafts/{d.id}/send", json={"body": "hi"}, headers=auth())
        assert r.status_code == 409, status
    assert connectors["gmail"].sends == []


def test_empty_body_rejected(client, db, cipher, connectors):
    d = make_draft(db, add_thread(db, add_account(db, cipher)))
    assert client.post(f"/drafts/{d.id}/send", json={"body": "   "},
                       headers=auth()).status_code == 400
    assert client.post(f"/drafts/{d.id}/send", json={"body": ""},
                       headers=auth()).status_code == 422
    assert connectors["gmail"].sends == []


def test_other_users_cannot_edit_send_or_discard(client, db, cipher, connectors):
    d = make_draft(db, add_thread(db, add_account(db, cipher)))
    h = auth("user-b")
    assert client.patch(f"/drafts/{d.id}", json={"body": "x"}, headers=h).status_code == 404
    assert client.post(f"/drafts/{d.id}/send", json={"body": "x"}, headers=h).status_code == 404
    assert client.post(f"/drafts/{d.id}/discard", headers=h).status_code == 404
    assert connectors["gmail"].sends == []
    assert client.get("/drafts", headers=h).json() == []


def test_closed_instagram_window_refused_and_draft_kept(client, db, cipher, connectors):
    acc = add_account(db, cipher, provider="instagram")
    t = add_thread(db, acc, counterpart="999", external_thread_id="999")
    d = make_draft(db, t)
    connectors["instagram"].send_error = SendNotAllowedError("window closed")
    r = client.post(f"/drafts/{d.id}/send", json={"body": "hi"}, headers=auth())
    assert r.status_code == 409 and "window closed" in r.json()["detail"]
    db.expire_all()
    assert db.get(Draft, d.id).status == "pending"  # released so it can still be copied/sent


def test_provider_error_releases_draft(client, db, cipher, connectors):
    d = make_draft(db, add_thread(db, add_account(db, cipher)), status="edited")
    connectors["gmail"].send_error = ConnectorError("boom")
    assert client.post(f"/drafts/{d.id}/send", json={"body": "x"},
                       headers=auth()).status_code == 502
    db.expire_all()
    assert db.get(Draft, d.id).status == "edited"


def test_auth_expired_marks_account_for_reconnect(client, db, cipher, connectors):
    acc = add_account(db, cipher)
    d = make_draft(db, add_thread(db, acc))
    connectors["gmail"].send_error = AuthExpiredError("expired")
    r = client.post(f"/drafts/{d.id}/send", json={"body": "x"}, headers=auth())
    assert r.status_code == 409 and "reconnect" in r.json()["detail"]
    db.expire_all()
    assert db.get(ConnectedAccount, acc.id).status == "error"


def test_send_refreshes_expiring_token_first(client, db, cipher, connectors):
    from app.connectors.base import TokenBundle

    acc = add_account(db, cipher, expires_at=NOW + timedelta(minutes=1))
    connectors["gmail"].refresh_result = TokenBundle(
        access_token="fresh", external_id="", handle="", expires_at=NOW + timedelta(hours=1))
    d = make_draft(db, add_thread(db, acc))
    assert client.post(f"/drafts/{d.id}/send", json={"body": "x"}, headers=auth()).status_code == 200
    assert connectors["gmail"].sends[0]["account"].access_token == "fresh"
    db.expire_all()
    assert cipher.decrypt(db.get(ConnectedAccount, acc.id).access_token_enc) == "fresh"


def test_first_reply_moves_new_lead_to_qualifying(client, db, cipher):
    t = add_thread(db, add_account(db, cipher))
    db.add(Lead(user_id="user-a", thread_id=t.id, source="gmail", stage=LeadStage.NEW))
    d = make_draft(db, t)
    client.post(f"/drafts/{d.id}/send", json={"body": "hi"}, headers=auth())
    db.expire_all()
    assert db.scalar(select(Lead)).stage == "qualifying"


def test_discard_and_list(client, db, cipher):
    t = add_thread(db, add_account(db, cipher))
    keep, drop = make_draft(db, t), make_draft(db, t)
    assert client.post(f"/drafts/{drop.id}/discard", headers=auth()).json()["status"] == "discarded"
    assert [d["id"] for d in client.get("/drafts", headers=auth()).json()] == [keep.id]
    assert client.patch(f"/drafts/{drop.id}", json={"body": "x"}, headers=auth()).status_code == 409


def test_regenerate_draft(client, db, cipher, llm):
    t = add_thread(db, add_account(db, cipher))
    old = make_draft(db, t)
    r = client.post(f"/threads/{t.id}/drafts", headers=auth())
    assert r.status_code == 201 and r.json()["status"] == "pending"
    db.expire_all()
    assert db.get(Draft, old.id).status == "superseded"
    r = client.post(f"/threads/{t.id}/drafts?kind=follow_up", headers=auth())
    assert r.json()["kind"] == "follow_up"
    assert client.post(f"/threads/{t.id}/drafts", headers=auth("user-b")).status_code == 404
