"""FastAPI application factory."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agent.llm import LLM
from app.auth import JWTVerifier
from app.config import Settings, get_settings
from app.connectors.base import Connector
from app.connectors.gmail import GmailConnector
from app.connectors.instagram import InstagramConnector
from app.crypto import TokenCipher
from app.db import Base, make_engine, make_sessionmaker
from app.routes import bookings, connections, drafts, leads, profile, stats, threads, webhooks

log = logging.getLogger(__name__)


def build_connectors(settings: Settings) -> dict[str, Connector]:
    return {
        "gmail": GmailConnector(
            settings.google_client_id, settings.google_client_secret, settings.gmail_redirect_uri,
            backfill_query=settings.gmail_backfill_query, backfill_max=settings.gmail_backfill_max,
        ),
        "instagram": InstagramConnector(
            settings.instagram_app_id, settings.instagram_app_secret,
            settings.instagram_redirect_uri, graph_version=settings.instagram_graph_version,
        ),
    }


def build_llm(settings: Settings) -> LLM | None:
    try:
        from app.agent.llm import ClaudeLLM

        return ClaudeLLM(model=settings.anthropic_model)
    except Exception as e:  # missing credentials should not stop the API from serving
        log.warning("Claude client unavailable, agent disabled: %s", e)
        return None


def build_verifier(settings: Settings) -> JWTVerifier:
    jwks = f"{settings.supabase_url}/auth/v1/.well-known/jwks.json" if settings.supabase_url else ""
    return JWTVerifier(audience=settings.supabase_jwt_audience,
                       hs256_secret=settings.supabase_jwt_secret, jwks_url=jwks)


def create_app(settings: Settings | None = None, *, sessionmaker=None, connectors=None,
               llm: LLM | None = None, verifier: JWTVerifier | None = None,
               cipher: TokenCipher | None = None, clock=None, create_tables: bool = False,
               ) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="gtmDJ API", version="0.1.0")
    if sessionmaker is None:
        engine = make_engine(settings.database_url)
        if create_tables:
            Base.metadata.create_all(engine)
        sessionmaker = make_sessionmaker(engine)
    app.state.settings = settings
    app.state.sessionmaker = sessionmaker
    app.state.connectors = connectors if connectors is not None else build_connectors(settings)
    app.state.llm = llm if llm is not None else build_llm(settings)
    app.state.verifier = verifier or build_verifier(settings)
    app.state.cipher = cipher or TokenCipher(settings.token_enc_key)
    if clock is not None:
        app.state.clock = clock

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    for r in (profile, connections, threads, drafts, leads, bookings, stats, webhooks):
        app.include_router(r.router)

    @app.get("/health")
    def health():
        return {"ok": True}

    return app


def app_factory() -> FastAPI:
    """Entrypoint for `uvicorn app.main:app_factory --factory`."""
    return create_app()
