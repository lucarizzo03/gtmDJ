"""Instagram DMs via the Instagram API with Instagram Login (Business/Creator accounts).

Threads are keyed by the counterpart's Instagram-scoped id (IGSID) so that webhook
events and conversation backfills land in the same thread.
"""

import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from urllib.parse import urlencode

import httpx

from app.connectors.base import (
    AccountRef,
    AuthExpiredError,
    ConnectorError,
    NormalizedMessage,
    ReplyContext,
    SendNotAllowedError,
    SendResult,
    SyncResult,
    TokenBundle,
)

AUTH_URL = "https://www.instagram.com/oauth/authorize"
SHORT_TOKEN_URL = "https://api.instagram.com/oauth/access_token"
GRAPH = "https://graph.instagram.com"
SCOPES = ["instagram_business_basic", "instagram_business_manage_messages"]

STANDARD_WINDOW = timedelta(hours=24)
HUMAN_AGENT_WINDOW = timedelta(days=7)


class SendWindow(StrEnum):
    STANDARD = "standard"  # within 24h of the last inbound message
    HUMAN_AGENT = "human_agent"  # 24h-7d: allowed with the HUMAN_AGENT tag
    CLOSED = "closed"


def send_window(last_inbound_at: datetime | None, now: datetime) -> SendWindow:
    if last_inbound_at is None:
        return SendWindow.CLOSED
    age = now - last_inbound_at
    if age <= STANDARD_WINDOW:
        return SendWindow.STANDARD
    if age <= HUMAN_AGENT_WINDOW:
        return SendWindow.HUMAN_AGENT
    return SendWindow.CLOSED


def window_closes_at(last_inbound_at: datetime | None) -> datetime | None:
    return last_inbound_at + HUMAN_AGENT_WINDOW if last_inbound_at else None


def verify_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    """Check Meta's X-Hub-Signature-256 header."""
    if not header or not header.startswith("sha256=") or not app_secret:
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


def _parse_time(value: str) -> datetime:
    # Graph returns e.g. 2026-12-01T18:22:05+0000
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S%z").astimezone(UTC)


def parse_webhook(payload: dict) -> dict[str, list[NormalizedMessage]]:
    """Group webhook message events by the receiving IG account id (entry.id)."""
    out: dict[str, list[NormalizedMessage]] = {}
    if payload.get("object") != "instagram":
        return out
    for entry in payload.get("entry", []):
        account_id = str(entry.get("id"))
        for ev in entry.get("messaging", []):
            msg = ev.get("message")
            if not msg or "mid" not in msg or msg.get("is_deleted"):
                continue
            sender = str(ev.get("sender", {}).get("id", ""))
            recipient = str(ev.get("recipient", {}).get("id", ""))
            echo = bool(msg.get("is_echo")) or sender == account_id
            counterpart = recipient if echo else sender
            sent_at = datetime.fromtimestamp(int(ev.get("timestamp", 0)) / 1000, tz=UTC)
            out.setdefault(account_id, []).append(NormalizedMessage(
                external_thread_id=counterpart,
                external_message_id=msg["mid"],
                direction="out" if echo else "in",
                counterpart_handle=counterpart,
                counterpart_name="",
                sender=sender,
                sender_name="",
                body=msg.get("text", "") or ("[attachment]" if msg.get("attachments") else ""),
                sent_at=sent_at,
            ))
    return out


class InstagramConnector:
    provider = "instagram"

    def __init__(self, app_id: str, app_secret: str, redirect_uri: str, *,
                 graph_version: str = "v23.0", http: httpx.Client | None = None):
        self.app_id = app_id
        self.app_secret = app_secret
        self.redirect_uri = redirect_uri
        self.graph_version = graph_version
        self.http = http or httpx.Client(timeout=30)

    @property
    def api(self) -> str:
        return f"{GRAPH}/{self.graph_version}"

    # --- OAuth ---------------------------------------------------------------
    def authorization_url(self, state: str) -> str:
        params = {
            "client_id": self.app_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": ",".join(SCOPES),
            "state": state,
        }
        return f"{AUTH_URL}?{urlencode(params)}"

    def _check(self, r: httpx.Response, what: str) -> dict:
        if r.status_code in (400, 401, 403):
            err = {}
            try:
                err = r.json().get("error", {})
            except ValueError:
                pass
            if err.get("code") == 190 or r.status_code == 401:
                raise AuthExpiredError(f"instagram token rejected during {what}")
            raise ConnectorError(f"instagram {what} failed: {err.get('message', r.status_code)}")
        if r.is_error:
            raise ConnectorError(f"instagram {what} failed: {r.status_code}")
        return r.json()

    def exchange_code(self, code: str) -> TokenBundle:
        short = self._check(self.http.post(SHORT_TOKEN_URL, data={
            "client_id": self.app_id,
            "client_secret": self.app_secret,
            "grant_type": "authorization_code",
            "redirect_uri": self.redirect_uri,
            "code": code,
        }), "code exchange")
        long = self._check(self.http.get(f"{GRAPH}/access_token", params={
            "grant_type": "ig_exchange_token",
            "client_secret": self.app_secret,
            "access_token": short["access_token"],
        }), "long-lived token exchange")
        me = self._check(self.http.get(f"{self.api}/me", params={
            "fields": "user_id,username", "access_token": long["access_token"],
        }), "profile lookup")
        return TokenBundle(
            access_token=long["access_token"],
            refresh_token=None,
            expires_at=datetime.now(UTC) + timedelta(seconds=int(long.get("expires_in", 0))),
            external_id=str(me.get("user_id") or short.get("user_id")),
            handle=me.get("username", ""),
            scopes=",".join(SCOPES),
        )

    def refresh(self, refresh_token: str | None, access_token: str) -> TokenBundle | None:
        """Long-lived IG tokens are refreshed with themselves (valid 60 days)."""
        data = self._check(self.http.get(f"{GRAPH}/refresh_access_token", params={
            "grant_type": "ig_refresh_token", "access_token": access_token,
        }), "token refresh")
        return TokenBundle(
            access_token=data["access_token"],
            expires_at=datetime.now(UTC) + timedelta(seconds=int(data.get("expires_in", 0))),
            external_id="",
            handle="",
        )

    # --- Backfill ------------------------------------------------------------
    def fetch_messages(self, account: AccountRef, cursor: str | None) -> SyncResult:
        since = datetime.fromisoformat(cursor) if cursor else None
        newest = since
        messages: list[NormalizedMessage] = []
        url = f"{self.api}/me/conversations"
        params: dict | None = {
            "platform": "instagram", "fields": "id,updated_time",
            "access_token": account.access_token,
        }
        while url:
            page = self._check(self.http.get(url, params=params), "conversation list")
            stop = False
            for conv in page.get("data", []):
                updated = _parse_time(conv["updated_time"])
                if since and updated <= since:
                    stop = True  # conversations are returned newest first
                    break
                newest = max(newest, updated) if newest else updated
                messages.extend(self._conversation_messages(account, conv["id"]))
            url = None if stop else page.get("paging", {}).get("next")
            params = None  # the `next` url already carries the query
        return SyncResult(messages=messages, cursor=newest.isoformat() if newest else cursor)

    def _conversation_messages(self, account: AccountRef, conv_id: str) -> list[NormalizedMessage]:
        data = self._check(self.http.get(f"{self.api}/{conv_id}", params={
            "fields": "messages{id,created_time,from,to,message}",
            "access_token": account.access_token,
        }), "conversation read")
        out = []
        for m in data.get("messages", {}).get("data", []):
            sender = m.get("from", {})
            recipients = m.get("to", {}).get("data", [])
            outbound = str(sender.get("id")) == account.external_id or (
                sender.get("username") and sender.get("username") == account.handle
            )
            other = recipients[0] if outbound and recipients else sender
            out.append(NormalizedMessage(
                external_thread_id=str(other.get("id")),
                external_message_id=m["id"],
                direction="out" if outbound else "in",
                counterpart_handle=str(other.get("id")),
                counterpart_name=other.get("username", ""),
                sender=str(sender.get("id", "")),
                sender_name=sender.get("username", ""),
                body=m.get("message", ""),
                sent_at=_parse_time(m["created_time"]),
            ))
        return out

    # --- Send (only ever called from the DJ's explicit send action) ---------
    def send(self, account: AccountRef, reply: ReplyContext, body: str,
             subject: str | None, now: datetime) -> SendResult:
        window = send_window(reply.last_inbound_at, now)
        if window == SendWindow.CLOSED:
            raise SendNotAllowedError(
                "Instagram's reply window has closed; reply from the Instagram app"
            )
        payload: dict = {"recipient": {"id": reply.counterpart_handle}, "message": {"text": body}}
        if window == SendWindow.HUMAN_AGENT:
            payload["messaging_type"] = "MESSAGE_TAG"
            payload["tag"] = "HUMAN_AGENT"
        r = self.http.post(
            f"{self.api}/{account.external_id}/messages",
            json=payload,
            headers={"Authorization": f"Bearer {account.access_token}"},
        )
        data = self._check(r, "send")
        return SendResult(
            external_message_id=data["message_id"],
            external_thread_id=reply.external_thread_id,
        )
