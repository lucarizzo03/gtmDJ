"""Connector interface shared by Gmail and Instagram."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol


class ConnectorError(Exception):
    """A provider API call failed."""


class AuthExpiredError(ConnectorError):
    """The provider rejected our credentials; the DJ must reconnect."""


class SendNotAllowedError(ConnectorError):
    """The provider does not allow sending this message right now (e.g. IG window closed)."""


@dataclass
class TokenBundle:
    access_token: str
    external_id: str
    handle: str
    refresh_token: str | None = None
    expires_at: datetime | None = None
    scopes: str = ""


@dataclass
class AccountRef:
    """What a connector needs to know about a connected account (tokens already decrypted)."""

    external_id: str
    handle: str
    access_token: str


@dataclass
class NormalizedMessage:
    external_thread_id: str
    external_message_id: str
    direction: str  # "in" | "out"
    counterpart_handle: str  # the other party (email address or IG scoped id)
    counterpart_name: str
    sender: str
    sender_name: str
    body: str
    sent_at: datetime
    subject: str = ""
    rfc822_message_id: str | None = None


@dataclass
class SyncResult:
    messages: list[NormalizedMessage] = field(default_factory=list)
    cursor: str | None = None


@dataclass
class ReplyContext:
    """Thread details a connector needs to send a reply in-thread."""

    external_thread_id: str
    counterpart_handle: str
    subject: str = ""
    last_rfc822_message_id: str | None = None
    references: list[str] = field(default_factory=list)
    last_inbound_at: datetime | None = None


@dataclass
class SendResult:
    external_message_id: str
    external_thread_id: str
    rfc822_message_id: str | None = None


class Connector(Protocol):
    provider: str

    def authorization_url(self, state: str) -> str: ...

    def exchange_code(self, code: str) -> TokenBundle: ...

    def refresh(self, refresh_token: str | None, access_token: str) -> TokenBundle | None:
        """Return fresh tokens, or None if this provider cannot refresh."""
        ...

    def fetch_messages(self, account: AccountRef, cursor: str | None) -> SyncResult: ...

    def send(
        self,
        account: AccountRef,
        reply: ReplyContext,
        body: str,
        subject: str | None,
        now: datetime,
    ) -> SendResult: ...
