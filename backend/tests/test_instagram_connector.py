import hashlib
import hmac
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
import respx

from app.connectors.base import (
    AccountRef,
    AuthExpiredError,
    ConnectorError,
    ReplyContext,
    SendNotAllowedError,
)
from app.connectors.instagram import (
    GRAPH,
    SHORT_TOKEN_URL,
    InstagramConnector,
    SendWindow,
    parse_webhook,
    send_window,
    verify_signature,
)
from tests.conftest import NOW

IG_ID = "17841400000000"
API = f"{GRAPH}/v23.0"
ACCOUNT = AccountRef(external_id=IG_ID, handle="dj_nova", access_token="igtok")


def connector() -> InstagramConnector:
    return InstagramConnector("appid", "appsecret", "http://api.test/connections/instagram/callback")


# --- send window ---------------------------------------------------------------
@pytest.mark.parametrize("age,expected", [
    (timedelta(minutes=5), SendWindow.STANDARD),
    (timedelta(hours=24), SendWindow.STANDARD),
    (timedelta(hours=25), SendWindow.HUMAN_AGENT),
    (timedelta(days=7), SendWindow.HUMAN_AGENT),
    (timedelta(days=7, seconds=1), SendWindow.CLOSED),
])
def test_send_window(age, expected):
    assert send_window(NOW - age, NOW) == expected


def test_send_window_closed_without_inbound():
    assert send_window(None, NOW) == SendWindow.CLOSED


# --- webhook signature -----------------------------------------------------------
def sign(body: bytes, secret="appsecret") -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_verify_signature():
    body = b'{"object":"instagram"}'
    assert verify_signature("appsecret", body, sign(body))
    assert not verify_signature("appsecret", body, sign(body, "wrong"))
    assert not verify_signature("appsecret", body, None)
    assert not verify_signature("appsecret", body, "sha1=abc")
    assert not verify_signature("", body, sign(body, ""))


# --- webhook parsing ---------------------------------------------------------------
def webhook_payload(*events, account=IG_ID):
    return {"object": "instagram", "entry": [{"id": account, "time": 1, "messaging": list(events)}]}


def test_parse_webhook_inbound_and_echo():
    payload = webhook_payload(
        {"sender": {"id": "999"}, "recipient": {"id": IG_ID}, "timestamp": 1796400000000,
         "message": {"mid": "mid.1", "text": "yo can you play our party?"}},
        {"sender": {"id": IG_ID}, "recipient": {"id": "999"}, "timestamp": 1796400060000,
         "message": {"mid": "mid.2", "text": "for sure", "is_echo": True}},
        {"sender": {"id": "999"}, "recipient": {"id": IG_ID}, "timestamp": 1,
         "read": {"mid": "mid.1"}},  # not a message event
    )
    msgs = parse_webhook(payload)[IG_ID]
    assert [(m.external_message_id, m.direction, m.external_thread_id) for m in msgs] == [
        ("mid.1", "in", "999"), ("mid.2", "out", "999"),
    ]
    assert msgs[0].body == "yo can you play our party?"


def test_parse_webhook_ignores_other_objects_and_attachment_only():
    assert parse_webhook({"object": "page", "entry": []}) == {}
    msgs = parse_webhook(webhook_payload(
        {"sender": {"id": "5"}, "recipient": {"id": IG_ID}, "timestamp": 1,
         "message": {"mid": "m", "attachments": [{"type": "image"}]}},
    ))[IG_ID]
    assert msgs[0].body == "[attachment]"


# --- OAuth ---------------------------------------------------------------------
def test_authorization_url_scopes():
    q = parse_qs(urlparse(connector().authorization_url("s")).query)
    assert q["scope"] == ["instagram_business_basic,instagram_business_manage_messages"]
    assert q["state"] == ["s"]


@respx.mock
def test_exchange_code_gets_long_lived_token_and_profile():
    respx.post(SHORT_TOKEN_URL).respond(json={"access_token": "short", "user_id": 123})
    respx.get(f"{GRAPH}/access_token").respond(json={"access_token": "long", "expires_in": 5184000})
    respx.get(f"{API}/me").respond(json={"user_id": IG_ID, "username": "dj_nova"})
    tb = connector().exchange_code("c0de")
    assert (tb.access_token, tb.external_id, tb.handle) == ("long", IG_ID, "dj_nova")
    assert tb.refresh_token is None


@respx.mock
def test_refresh_long_lived_token():
    respx.get(f"{GRAPH}/refresh_access_token").respond(
        json={"access_token": "newer", "expires_in": 5184000})
    assert connector().refresh(None, "long").access_token == "newer"


@respx.mock
def test_expired_token_error_code_190():
    respx.get(f"{GRAPH}/refresh_access_token").respond(
        400, json={"error": {"message": "expired", "code": 190}})
    with pytest.raises(AuthExpiredError):
        connector().refresh(None, "long")


# --- backfill -------------------------------------------------------------------
def conv_messages():
    return {"messages": {"data": [
        {"id": "mB", "created_time": "2026-12-03T10:05:00+0000",
         "from": {"id": IG_ID, "username": "dj_nova"},
         "to": {"data": [{"id": "999", "username": "warehouse9"}]}, "message": "what date?"},
        {"id": "mA", "created_time": "2026-12-03T10:00:00+0000",
         "from": {"id": "999", "username": "warehouse9"},
         "to": {"data": [{"id": IG_ID, "username": "dj_nova"}]}, "message": "book you?"},
    ]}}


@respx.mock
def test_backfill_reads_conversations_newer_than_cursor():
    respx.get(f"{API}/me/conversations").respond(json={"data": [
        {"id": "c1", "updated_time": "2026-12-03T10:05:00+0000"},
        {"id": "c0", "updated_time": "2026-11-01T00:00:00+0000"},
    ]})
    c1 = respx.get(f"{API}/c1").respond(json=conv_messages())
    c0 = respx.get(f"{API}/c0").respond(json={"messages": {"data": []}})
    result = connector().fetch_messages(ACCOUNT, "2026-11-15T00:00:00+00:00")
    assert c1.called and not c0.called
    by_id = {m.external_message_id: m for m in result.messages}
    assert by_id["mA"].direction == "in" and by_id["mB"].direction == "out"
    assert by_id["mA"].external_thread_id == by_id["mB"].external_thread_id == "999"
    assert by_id["mA"].counterpart_name == "warehouse9"
    assert result.cursor == "2026-12-03T10:05:00+00:00"


# --- send ---------------------------------------------------------------------
def reply(age: timedelta) -> ReplyContext:
    return ReplyContext(external_thread_id="999", counterpart_handle="999",
                        last_inbound_at=NOW - age)


@respx.mock
def test_send_within_24h_is_standard_message():
    route = respx.post(f"{API}/{IG_ID}/messages").respond(
        json={"recipient_id": "999", "message_id": "mid.out"})
    res = connector().send(ACCOUNT, reply(timedelta(hours=2)), "Let's do it", None, NOW)
    assert res.external_message_id == "mid.out"
    body = json.loads(route.calls[0].request.content)
    assert body == {"recipient": {"id": "999"}, "message": {"text": "Let's do it"}}
    assert route.calls[0].request.headers["Authorization"] == "Bearer igtok"


@respx.mock
def test_send_between_24h_and_7d_uses_human_agent_tag():
    route = respx.post(f"{API}/{IG_ID}/messages").respond(json={"message_id": "mid.out"})
    connector().send(ACCOUNT, reply(timedelta(days=3)), "Following up", None, NOW)
    body = json.loads(route.calls[0].request.content)
    assert body["tag"] == "HUMAN_AGENT" and body["messaging_type"] == "MESSAGE_TAG"


@respx.mock
def test_send_after_window_is_refused_without_calling_meta():
    route = respx.post(f"{API}/{IG_ID}/messages")
    with pytest.raises(SendNotAllowedError):
        connector().send(ACCOUNT, reply(timedelta(days=8)), "hi", None, NOW)
    assert not route.called


@respx.mock
def test_send_api_error_raises():
    respx.post(f"{API}/{IG_ID}/messages").respond(
        400, json={"error": {"message": "bad", "code": 10}})
    with pytest.raises(ConnectorError):
        connector().send(ACCOUNT, reply(timedelta(hours=1)), "hi", None, NOW)
