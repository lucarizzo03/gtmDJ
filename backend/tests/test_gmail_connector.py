import base64
import email
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx

from app.connectors.base import AccountRef, AuthExpiredError, ReplyContext
from app.connectors.gmail import (
    API,
    TOKEN_URL,
    GmailConnector,
    build_raw_reply,
    extract_body,
    parse_message,
    reply_subject,
    strip_quoted,
)
from tests.conftest import NOW

ACCOUNT = AccountRef(external_id="dj@example.com", handle="dj@example.com", access_token="tok")


def b64(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def gmail_msg(mid, thread="th1", *, frm="Maya <maya@nightshift.com>", to="dj@example.com",
              body="Hey, can we book you for Jan 17?", labels=("INBOX",), ts=1796400000000,
              subject="Booking Jan 17", html=False):
    part = {"mimeType": "text/html" if html else "text/plain", "body": {"data": b64(body)}}
    return {
        "id": mid, "threadId": thread, "labelIds": list(labels), "internalDate": str(ts),
        "payload": {
            "mimeType": "multipart/alternative",
            "headers": [
                {"name": "From", "value": frm}, {"name": "To", "value": to},
                {"name": "Subject", "value": subject},
                {"name": "Message-ID", "value": f"<{mid}@mail.test>"},
            ],
            "parts": [part],
        },
    }


def connector(**kw) -> GmailConnector:
    return GmailConnector("cid", "csecret", "http://api.test/connections/gmail/callback", **kw)


# --- parsing -----------------------------------------------------------------
def test_parse_inbound_message():
    m = parse_message(gmail_msg("a1"), "dj@example.com")
    assert m.direction == "in"
    assert m.counterpart_handle == "maya@nightshift.com"
    assert m.counterpart_name == "Maya"
    assert m.external_thread_id == "th1"
    assert m.body == "Hey, can we book you for Jan 17?"
    assert m.rfc822_message_id == "<a1@mail.test>"
    assert m.sent_at.tzinfo is not None


def test_parse_outbound_message_uses_recipient_as_counterpart():
    m = parse_message(
        gmail_msg("a2", frm="DJ Nova <dj@example.com>", to="Maya <maya@nightshift.com>",
                  labels=("SENT",)),
        "dj@example.com",
    )
    assert m.direction == "out"
    assert m.counterpart_handle == "maya@nightshift.com"


def test_extract_body_falls_back_to_html():
    payload = gmail_msg("a3", body="<p>Hi<br>there &amp; you</p>", html=True)["payload"]
    assert extract_body(payload) == "Hi\nthere & you"


def test_strip_quoted_reply():
    text = "Sounds good!\n\nOn Tue, Dec 1, 2026 at 9:00 PM Maya <m@x.com> wrote:\n> old stuff"
    assert strip_quoted(text) == "Sounds good!"
    assert strip_quoted("line\n> quoted\nmore") == "line\nmore"


def test_reply_subject():
    assert reply_subject("Booking") == "Re: Booking"
    assert reply_subject("RE: Booking") == "RE: Booking"
    assert reply_subject("") == "Re: booking"


def test_build_raw_reply_threads_headers():
    reply = ReplyContext(external_thread_id="th1", counterpart_handle="maya@nightshift.com",
                         subject="Booking", last_rfc822_message_id="<a1@mail.test>",
                         references=["<a0@mail.test>"])
    raw, mid = build_raw_reply("dj@example.com", reply, "Yes, I'm in!", None)
    msg = email.message_from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
    assert msg["To"] == "maya@nightshift.com"
    assert msg["Subject"] == "Re: Booking"
    assert msg["In-Reply-To"] == "<a1@mail.test>"
    assert msg["References"] == "<a0@mail.test> <a1@mail.test>"
    assert msg["Message-ID"] == mid
    assert "Yes, I'm in!" in msg.get_payload()


# --- OAuth -------------------------------------------------------------------
def test_authorization_url_requests_offline_read_and_send():
    url = connector().authorization_url("st4te")
    q = parse_qs(urlparse(url).query)
    assert q["state"] == ["st4te"]
    assert q["access_type"] == ["offline"]
    scopes = q["scope"][0].split()
    assert "https://www.googleapis.com/auth/gmail.readonly" in scopes
    assert "https://www.googleapis.com/auth/gmail.send" in scopes
    assert not any("gmail.modify" in s or "mail.google.com" in s for s in scopes)


@respx.mock
def test_exchange_code():
    respx.post(TOKEN_URL).respond(json={
        "access_token": "at", "refresh_token": "rt", "expires_in": 3599, "scope": "s",
    })
    respx.get(f"{API}/profile").respond(json={"emailAddress": "DJ@Example.com", "historyId": "5"})
    tb = connector().exchange_code("code123")
    assert (tb.access_token, tb.refresh_token, tb.external_id) == ("at", "rt", "dj@example.com")
    assert b"code=code123" in respx.calls[0].request.content


@respx.mock
def test_refresh_bad_grant_raises_auth_expired():
    respx.post(TOKEN_URL).respond(400, json={"error": "invalid_grant"})
    with pytest.raises(AuthExpiredError):
        connector().refresh("rt", "at")


def test_refresh_without_refresh_token_returns_none():
    assert connector().refresh(None, "at") is None


# --- Sync --------------------------------------------------------------------
@respx.mock
def test_backfill_lists_pages_fetches_messages_and_returns_history_cursor():
    respx.get(f"{API}/profile").respond(json={"emailAddress": "dj@example.com", "historyId": "900"})
    respx.get(f"{API}/messages", params={"pageToken": "p2"}).respond(
        json={"messages": [{"id": "c"}]})
    respx.get(f"{API}/messages").respond(
        json={"messages": [{"id": "a"}, {"id": "b"}], "nextPageToken": "p2"})
    respx.get(f"{API}/messages/a").respond(json=gmail_msg("a"))
    respx.get(f"{API}/messages/b").respond(json=gmail_msg("b", labels=("DRAFT",)))
    respx.get(f"{API}/messages/c").respond(404)
    result = connector().fetch_messages(ACCOUNT, None)
    assert [m.external_message_id for m in result.messages] == ["a"]  # draft + deleted skipped
    assert result.cursor == "900"
    assert respx.calls[1].request.headers["Authorization"] == "Bearer tok"


@respx.mock
def test_backfill_respects_max():
    respx.get(f"{API}/profile").respond(json={"emailAddress": "dj@example.com", "historyId": "1"})
    respx.get(f"{API}/messages").respond(json={"messages": [{"id": "a"}, {"id": "b"}]})
    respx.get(f"{API}/messages/a").respond(json=gmail_msg("a"))
    result = connector(backfill_max=1).fetch_messages(ACCOUNT, None)
    assert [m.external_message_id for m in result.messages] == ["a"]


@respx.mock
def test_incremental_sync_uses_history():
    respx.get(f"{API}/history").respond(json={
        "historyId": "1200",
        "history": [{"messagesAdded": [{"message": {"id": "n1"}}, {"message": {"id": "n1"}}]}],
    })
    respx.get(f"{API}/messages/n1").respond(json=gmail_msg("n1"))
    result = connector().fetch_messages(ACCOUNT, "1000")
    assert [m.external_message_id for m in result.messages] == ["n1"]
    assert result.cursor == "1200"
    assert "startHistoryId=1000" in str(respx.calls[0].request.url)


@respx.mock
def test_expired_history_cursor_falls_back_to_backfill():
    respx.get(f"{API}/history").respond(404)
    respx.get(f"{API}/profile").respond(json={"emailAddress": "dj@example.com", "historyId": "77"})
    respx.get(f"{API}/messages").respond(json={"messages": []})
    assert connector().fetch_messages(ACCOUNT, "1").cursor == "77"


@respx.mock
def test_unauthorized_raises_auth_expired():
    respx.get(f"{API}/history").respond(401)
    with pytest.raises(AuthExpiredError):
        connector().fetch_messages(ACCOUNT, "1")


# --- Send --------------------------------------------------------------------
@respx.mock
def test_send_posts_raw_mime_in_thread():
    route = respx.post(f"{API}/messages/send").respond(json={"id": "s1", "threadId": "th1"})
    reply = ReplyContext(external_thread_id="th1", counterpart_handle="maya@nightshift.com",
                         subject="Booking", last_rfc822_message_id="<a1@mail.test>")
    res = connector().send(ACCOUNT, reply, "Count me in", None, NOW)
    assert res.external_message_id == "s1"
    sent = route.calls[0].request
    body = httpx.Response(200, content=sent.content).json()
    assert body["threadId"] == "th1"
    assert sent.headers["Authorization"] == "Bearer tok"
    raw = body["raw"]
    mime = email.message_from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
    assert "Count me in" in mime.get_payload()
