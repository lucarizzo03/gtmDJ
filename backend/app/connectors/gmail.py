"""Gmail connector over the Gmail REST API (read + send; never auto-sends)."""

import base64
import html
import re
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import getaddresses, make_msgid, parseaddr
from urllib.parse import urlencode

import httpx

from app.connectors.base import (
    AccountRef,
    AuthExpiredError,
    ConnectorError,
    NormalizedMessage,
    ReplyContext,
    SendResult,
    SyncResult,
    TokenBundle,
)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "openid",
    "email",
]

_QUOTE_HEADER = re.compile(r"^On .+wrote:\s*$", re.MULTILINE)
_TAG = re.compile(r"<[^>]+>")


def _b64url_decode(data: str) -> str:
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded).decode("utf-8", errors="replace")


def strip_quoted(text: str) -> str:
    """Drop the quoted previous message that mail clients append to replies."""
    m = _QUOTE_HEADER.search(text)
    if m:
        text = text[: m.start()]
    lines = [ln for ln in text.splitlines() if not ln.startswith(">")]
    return "\n".join(lines).strip()


def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", raw)
    return html.unescape(_TAG.sub("", raw)).strip()


def extract_body(payload: dict) -> str:
    """Prefer text/plain; fall back to stripped text/html."""
    plain: list[str] = []
    htmls: list[str] = []

    def walk(part: dict) -> None:
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if data and mime == "text/plain":
            plain.append(_b64url_decode(data))
        elif data and mime == "text/html":
            htmls.append(_b64url_decode(data))
        for sub in part.get("parts", []) or []:
            walk(sub)

    walk(payload)
    if plain:
        return strip_quoted("\n".join(plain))
    if htmls:
        return strip_quoted(html_to_text("\n".join(htmls)))
    return ""


def parse_message(msg: dict, own_address: str) -> NormalizedMessage:
    headers = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}
    from_name, from_addr = parseaddr(headers.get("from", ""))
    to_addrs = getaddresses([headers.get("to", "")])
    outbound = "SENT" in msg.get("labelIds", []) or from_addr.lower() == own_address.lower()
    if outbound:
        cp_name, cp_addr = to_addrs[0] if to_addrs else ("", "")
    else:
        cp_name, cp_addr = from_name, from_addr
    sent_at = datetime.fromtimestamp(int(msg.get("internalDate", "0")) / 1000, tz=UTC)
    return NormalizedMessage(
        external_thread_id=msg["threadId"],
        external_message_id=msg["id"],
        direction="out" if outbound else "in",
        counterpart_handle=cp_addr.lower(),
        counterpart_name=cp_name,
        sender=from_addr.lower(),
        sender_name=from_name,
        body=extract_body(msg.get("payload", {})),
        sent_at=sent_at,
        subject=headers.get("subject", ""),
        rfc822_message_id=headers.get("message-id"),
    )


def reply_subject(subject: str) -> str:
    subject = subject.strip()
    if not subject:
        return "Re: booking"
    return subject if subject.lower().startswith("re:") else f"Re: {subject}"


def build_raw_reply(
    from_addr: str, reply: ReplyContext, body: str, subject: str | None
) -> tuple[str, str]:
    """Return (base64url raw MIME, Message-ID) for an in-thread reply."""
    msg = EmailMessage()
    msg["From"] = from_addr
    msg["To"] = reply.counterpart_handle
    msg["Subject"] = subject or reply_subject(reply.subject)
    message_id = make_msgid(domain="gtmdj.app")
    msg["Message-ID"] = message_id
    if reply.last_rfc822_message_id:
        msg["In-Reply-To"] = reply.last_rfc822_message_id
        refs = [r for r in reply.references if r]
        if reply.last_rfc822_message_id not in refs:
            refs.append(reply.last_rfc822_message_id)
        msg["References"] = " ".join(refs)
    msg.set_content(body)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode().rstrip("=")
    return raw, message_id


class GmailConnector:
    provider = "gmail"

    def __init__(self, client_id: str, client_secret: str, redirect_uri: str, *,
                 backfill_query: str = "newer_than:30d", backfill_max: int = 100,
                 http: httpx.Client | None = None):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self.backfill_query = backfill_query
        self.backfill_max = backfill_max
        self.http = http or httpx.Client(timeout=30)

    # --- OAuth ---------------------------------------------------------------
    def authorization_url(self, state: str) -> str:
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": state,
        }
        return f"{AUTH_URL}?{urlencode(params)}"

    def _token_request(self, data: dict) -> dict:
        r = self.http.post(TOKEN_URL, data={
            **data, "client_id": self.client_id, "client_secret": self.client_secret,
        })
        if r.status_code in (400, 401):
            raise AuthExpiredError(f"google token error: {r.text}")
        if r.is_error:
            raise ConnectorError(f"google token error {r.status_code}")
        return r.json()

    def exchange_code(self, code: str) -> TokenBundle:
        tok = self._token_request({
            "code": code, "grant_type": "authorization_code", "redirect_uri": self.redirect_uri,
        })
        profile = self._get("/profile", tok["access_token"])
        return TokenBundle(
            access_token=tok["access_token"],
            refresh_token=tok.get("refresh_token"),
            expires_at=datetime.now(UTC) + timedelta(seconds=int(tok.get("expires_in", 3600))),
            external_id=profile["emailAddress"].lower(),
            handle=profile["emailAddress"].lower(),
            scopes=tok.get("scope", ""),
        )

    def refresh(self, refresh_token: str | None, access_token: str) -> TokenBundle | None:
        if not refresh_token:
            return None
        tok = self._token_request({"refresh_token": refresh_token, "grant_type": "refresh_token"})
        return TokenBundle(
            access_token=tok["access_token"],
            refresh_token=tok.get("refresh_token", refresh_token),
            expires_at=datetime.now(UTC) + timedelta(seconds=int(tok.get("expires_in", 3600))),
            external_id="",
            handle="",
            scopes=tok.get("scope", ""),
        )

    # --- API helpers ---------------------------------------------------------
    def _get(self, path: str, token: str, params: dict | None = None) -> dict:
        r = self.http.get(f"{API}{path}", params=params,
                          headers={"Authorization": f"Bearer {token}"})
        if r.status_code == 401:
            raise AuthExpiredError("gmail access token rejected")
        if r.status_code == 404:
            raise LookupError(path)
        if r.is_error:
            raise ConnectorError(f"gmail GET {path} -> {r.status_code}")
        return r.json()

    def _fetch_ids(self, account: AccountRef, ids: list[str]) -> list[NormalizedMessage]:
        out = []
        for mid in ids:
            try:
                msg = self._get(f"/messages/{mid}", account.access_token, {"format": "full"})
            except LookupError:
                continue  # deleted since it was listed
            if "DRAFT" in msg.get("labelIds", []) or "CHAT" in msg.get("labelIds", []):
                continue
            out.append(parse_message(msg, account.handle))
        return out

    def _backfill(self, account: AccountRef) -> SyncResult:
        profile = self._get("/profile", account.access_token)
        ids: list[str] = []
        page_token = None
        while len(ids) < self.backfill_max:
            params = {"q": self.backfill_query, "maxResults": min(100, self.backfill_max)}
            if page_token:
                params["pageToken"] = page_token
            data = self._get("/messages", account.access_token, params)
            ids.extend(m["id"] for m in data.get("messages", []))
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        ids = ids[: self.backfill_max]
        return SyncResult(messages=self._fetch_ids(account, ids), cursor=str(profile["historyId"]))

    def fetch_messages(self, account: AccountRef, cursor: str | None) -> SyncResult:
        if not cursor:
            return self._backfill(account)
        ids: list[str] = []
        page_token = None
        new_cursor = cursor
        while True:
            params = {"startHistoryId": cursor, "historyTypes": "messageAdded"}
            if page_token:
                params["pageToken"] = page_token
            try:
                data = self._get("/history", account.access_token, params)
            except LookupError:
                # history id too old: Gmail tells us to do a full sync
                return self._backfill(account)
            for h in data.get("history", []):
                for added in h.get("messagesAdded", []):
                    mid = added["message"]["id"]
                    if mid not in ids:
                        ids.append(mid)
            new_cursor = str(data.get("historyId", new_cursor))
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        return SyncResult(messages=self._fetch_ids(account, ids), cursor=new_cursor)

    # --- Send (only ever called from the DJ's explicit send action) ---------
    def send(self, account: AccountRef, reply: ReplyContext, body: str,
             subject: str | None, now: datetime) -> SendResult:
        raw, message_id = build_raw_reply(account.handle, reply, body, subject)
        r = self.http.post(
            f"{API}/messages/send",
            json={"raw": raw, "threadId": reply.external_thread_id},
            headers={"Authorization": f"Bearer {account.access_token}"},
        )
        if r.status_code == 401:
            raise AuthExpiredError("gmail access token rejected")
        if r.is_error:
            raise ConnectorError(f"gmail send failed: {r.status_code}")
        data = r.json()
        return SendResult(
            external_message_id=data["id"],
            external_thread_id=data.get("threadId", reply.external_thread_id),
            rfc822_message_id=message_id,
        )
