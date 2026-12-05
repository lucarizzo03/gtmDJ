"""Shared fixtures. Nothing here talks to real Meta, Google, Supabase or Anthropic."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.agent.schemas import DraftResult, ExtractionResult, TriageResult
from app.auth import JWTVerifier
from app.config import Settings
from app.connectors.base import (
    AccountRef,
    NormalizedMessage,
    ReplyContext,
    SendResult,
    SyncResult,
    TokenBundle,
)
from app.crypto import TokenCipher
from app.db import Base, make_sessionmaker
from app.main import create_app
from app.models import ConnectedAccount, Contact, Message, Thread

JWT_SECRET = "test-supabase-jwt-secret-at-least-32-bytes!"
NOW = datetime(2026, 12, 4, 18, 0, tzinfo=UTC)


# --- Fake LLM ----------------------------------------------------------------
def default_triage() -> TriageResult:
    return TriageResult(category="booking_inquiry", confidence=0.92, reason="Asks to book a set")


def default_extraction(**over) -> ExtractionResult:
    data = dict(
        summary="Promoter wants a 2h set at Warehouse 9 on Jan 17",
        event_date="2027-01-17", venue="Warehouse 9", city="Brooklyn", fee_offered=800.0,
        currency="USD", set_length_minutes=120, contact_name="Maya", contact_org="Night Shift",
        contact_type="promoter", suggested_stage="qualifying",
        open_questions=["set time", "hospitality"],
    )
    data.update(over)
    return ExtractionResult(**data)


def default_draft() -> DraftResult:
    return DraftResult(subject=None, body="Hey Maya! Jan 17 works. Can you share set time?")


@dataclass
class FakeLLM:
    """Returns preset structured outputs by schema; records each call."""

    responses: dict[type, object] = field(default_factory=dict)
    calls: list[dict] = field(default_factory=list)

    def __post_init__(self):
        self.responses.setdefault(TriageResult, default_triage)
        self.responses.setdefault(ExtractionResult, default_extraction)
        self.responses.setdefault(DraftResult, default_draft)

    def parse(self, *, system, prompt, schema, effort="medium", max_tokens=4000):
        self.calls.append({"system": system, "prompt": prompt, "schema": schema, "effort": effort})
        resp = self.responses[schema]
        if isinstance(resp, Exception):
            raise resp
        value = resp() if callable(resp) else resp
        assert isinstance(value, BaseModel)
        return value

    def schemas_called(self) -> list[type]:
        return [c["schema"] for c in self.calls]


# --- Fake connector ----------------------------------------------------------
@dataclass
class FakeConnector:
    provider: str
    sync_results: list[SyncResult] = field(default_factory=list)
    sends: list[dict] = field(default_factory=list)
    send_error: Exception | None = None
    exchange_result: TokenBundle | None = None
    refresh_result: TokenBundle | None = None
    refresh_calls: int = 0
    fetch_calls: list = field(default_factory=list)

    def authorization_url(self, state: str) -> str:
        return f"https://auth.example/{self.provider}?state={state}"

    def exchange_code(self, code: str) -> TokenBundle:
        assert self.exchange_result is not None
        return self.exchange_result

    def refresh(self, refresh_token, access_token):
        self.refresh_calls += 1
        return self.refresh_result

    def fetch_messages(self, account: AccountRef, cursor):
        self.fetch_calls.append((account, cursor))
        return self.sync_results.pop(0) if self.sync_results else SyncResult(cursor=cursor)

    def send(self, account: AccountRef, reply: ReplyContext, body, subject, now):
        if self.send_error:
            raise self.send_error
        self.sends.append({"account": account, "reply": reply, "body": body, "subject": subject})
        n = len(self.sends)
        return SendResult(external_message_id=f"sent-{n}",
                          external_thread_id=reply.external_thread_id,
                          rfc822_message_id=f"<sent-{n}@gtmdj.app>")


# --- Core fixtures -------------------------------------------------------------
@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        database_url="sqlite://",
        app_secret="test-app-secret-0123456789abcdef0123",
        token_enc_key=Fernet.generate_key().decode(),
        supabase_jwt_secret=JWT_SECRET,
        instagram_app_secret="ig-app-secret",
        meta_webhook_verify_token="verify-me",
        frontend_url="http://frontend.test",
    )


@pytest.fixture
def sessionmaker():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield make_sessionmaker(engine)
    engine.dispose()


@pytest.fixture
def db(sessionmaker):
    s = sessionmaker()
    yield s
    s.close()


@pytest.fixture
def cipher(settings) -> TokenCipher:
    return TokenCipher(settings.token_enc_key)


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def connectors() -> dict[str, FakeConnector]:
    return {"gmail": FakeConnector("gmail"), "instagram": FakeConnector("instagram")}


@pytest.fixture
def clock() -> Callable[[], datetime]:
    return lambda: NOW


@pytest.fixture
def app(settings, sessionmaker, connectors, llm, cipher, clock):
    return create_app(
        settings, sessionmaker=sessionmaker, connectors=connectors, llm=llm,
        verifier=JWTVerifier(audience="authenticated", hs256_secret=JWT_SECRET),
        cipher=cipher, clock=clock,
    )


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app)


def make_token(user_id: str, *, secret: str = JWT_SECRET, aud: str = "authenticated",
               exp_delta: timedelta = timedelta(hours=1)) -> str:
    return jwt.encode(
        {"sub": user_id, "aud": aud, "exp": datetime.now(UTC) + exp_delta, "role": "authenticated"},
        secret, algorithm="HS256",
    )


def auth(user_id: str = "user-a") -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(user_id)}"}


# --- Data builders -----------------------------------------------------------
def add_account(db, cipher, *, user_id="user-a", provider="gmail", external_id=None,
                handle=None, expires_at=None) -> ConnectedAccount:
    external_id = external_id or ("dj@example.com" if provider == "gmail" else "17841400000000")
    acc = ConnectedAccount(
        user_id=user_id, provider=provider, external_id=external_id,
        handle=handle or (external_id if provider == "gmail" else "dj_nova"),
        access_token_enc=cipher.encrypt("access-token"),
        refresh_token_enc=cipher.encrypt("refresh-token"),
        token_expires_at=expires_at or NOW + timedelta(days=30),
    )
    db.add(acc)
    db.commit()
    return acc


def nmsg(i: int, *, direction="in", thread="t1", at=None, body="Hi! Are you free Jan 17?",
         counterpart="maya@nightshift.com", subject="Booking: Jan 17", rfc=None) -> NormalizedMessage:
    return NormalizedMessage(
        external_thread_id=thread,
        external_message_id=f"m{i}",
        direction=direction,
        counterpart_handle=counterpart,
        counterpart_name="Maya" if direction == "in" else "",
        sender=counterpart if direction == "in" else "dj@example.com",
        sender_name="Maya" if direction == "in" else "",
        body=body,
        sent_at=at or NOW - timedelta(hours=2),
        subject=subject,
        rfc822_message_id=rfc or f"<m{i}@mail.test>",
    )


def add_thread(db, account, *, messages: list[tuple[str, str, datetime]] | None = None,
               counterpart="maya@nightshift.com", subject="Booking: Jan 17",
               external_thread_id="t1") -> Thread:
    """messages: (direction, body, sent_at)."""
    contact = Contact(user_id=account.user_id, provider=account.provider, handle=counterpart,
                      display_name="Maya")
    db.add(contact)
    db.flush()
    messages = messages or [("in", "Hi! Can we book you Jan 17 at Warehouse 9?",
                             NOW - timedelta(hours=2))]
    t = Thread(user_id=account.user_id, account_id=account.id, provider=account.provider,
               external_thread_id=external_thread_id, contact_id=contact.id, subject=subject)
    db.add(t)
    db.flush()
    for i, (direction, body, at) in enumerate(messages):
        db.add(Message(user_id=account.user_id, thread_id=t.id,
                       external_message_id=f"{external_thread_id}-m{i}", direction=direction,
                       sender=counterpart if direction == "in" else account.handle,
                       body=body, sent_at=at, rfc822_message_id=f"<{external_thread_id}-{i}@x>"))
        t.last_message_at = max(t.last_message_at or at, at)
        if direction == "in":
            t.last_inbound_at = max(t.last_inbound_at or at, at)
    db.commit()
    db.refresh(t)
    return t
