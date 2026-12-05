"""FastAPI dependencies. Everything external lives on app.state so tests can swap it."""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy.orm import Session

from app.agent.llm import LLM
from app.config import Settings
from app.connectors.base import Connector
from app.crypto import TokenCipher


def get_db(request: Request) -> Iterator[Session]:
    db = request.app.state.sessionmaker()
    try:
        yield db
    finally:
        db.close()


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_connectors(request: Request) -> dict[str, Connector]:
    return request.app.state.connectors


def get_cipher(request: Request) -> TokenCipher:
    return request.app.state.cipher


def get_llm(request: Request) -> LLM | None:
    return request.app.state.llm


def get_clock(request: Request) -> Callable[[], datetime]:
    return getattr(request.app.state, "clock", lambda: datetime.now(UTC))
