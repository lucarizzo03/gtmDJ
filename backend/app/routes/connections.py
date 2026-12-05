from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.llm import LLM
from app.api_schemas import ConnectionOut
from app.auth import current_user_id
from app.config import Settings
from app.connectors.base import Connector, ConnectorError
from app.crypto import TokenCipher
from app.deps import get_cipher, get_clock, get_connectors, get_db, get_llm, get_settings_dep
from app.models import ConnectedAccount
from app.oauth_state import make_state, read_state
from app.services.sync import sync_account
from app.services.tokens import store_tokens

router = APIRouter(prefix="/connections", tags=["connections"])


def _connector(provider: str, connectors: dict[str, Connector]) -> Connector:
    if provider not in connectors:
        raise HTTPException(404, "unknown provider")
    return connectors[provider]


@router.get("", response_model=list[ConnectionOut])
def list_connections(user_id: str = Depends(current_user_id), db: Session = Depends(get_db)):
    return db.scalars(select(ConnectedAccount).where(
        ConnectedAccount.user_id == user_id, ConnectedAccount.status != "disconnected",
    ).order_by(ConnectedAccount.created_at)).all()


@router.get("/{provider}/start")
def start_oauth(provider: str, user_id: str = Depends(current_user_id),
                connectors=Depends(get_connectors), settings: Settings = Depends(get_settings_dep),
                clock: Callable[[], datetime] = Depends(get_clock)):
    connector = _connector(provider, connectors)
    state = make_state(settings.app_secret, user_id, provider, clock())
    return {"url": connector.authorization_url(state)}


@router.get("/{provider}/callback")
def oauth_callback(provider: str, state: str, code: str | None = None, error: str | None = None,
                   db: Session = Depends(get_db), connectors=Depends(get_connectors),
                   settings: Settings = Depends(get_settings_dep),
                   cipher: TokenCipher = Depends(get_cipher),
                   clock: Callable[[], datetime] = Depends(get_clock)):
    """Browser redirect target. The signed state identifies the user (no bearer token here)."""
    connector = _connector(provider, connectors)
    back = f"{settings.frontend_url}/connections"
    try:
        user_id = read_state(settings.app_secret, state, provider, clock())
    except ValueError:
        raise HTTPException(400, "invalid or expired state") from None
    if error or not code:
        return RedirectResponse(f"{back}?error={provider}", status_code=302)
    try:
        tokens = connector.exchange_code(code)
    except ConnectorError:
        return RedirectResponse(f"{back}?error={provider}", status_code=302)

    account = db.scalar(select(ConnectedAccount).where(
        ConnectedAccount.user_id == user_id,
        ConnectedAccount.provider == provider,
        ConnectedAccount.external_id == tokens.external_id,
    ))
    if account is None:
        account = ConnectedAccount(user_id=user_id, provider=provider,
                                   external_id=tokens.external_id, access_token_enc="")
        db.add(account)
    account.handle = tokens.handle
    account.status = "active"
    account.last_error = None
    store_tokens(account, cipher, tokens)
    db.commit()
    return RedirectResponse(f"{back}?connected={provider}", status_code=302)


@router.delete("/{account_id}", status_code=204)
def disconnect(account_id: str, user_id: str = Depends(current_user_id),
               db: Session = Depends(get_db)):
    account = db.get(ConnectedAccount, account_id)
    if account is None or account.user_id != user_id:
        raise HTTPException(404, "connection not found")
    account.status = "disconnected"
    account.access_token_enc = ""
    account.refresh_token_enc = None
    db.commit()


@router.post("/{account_id}/sync")
def sync_now(account_id: str, user_id: str = Depends(current_user_id),
             db: Session = Depends(get_db), connectors=Depends(get_connectors),
             cipher: TokenCipher = Depends(get_cipher), llm: LLM | None = Depends(get_llm),
             clock: Callable[[], datetime] = Depends(get_clock)):
    account = db.get(ConnectedAccount, account_id)
    if account is None or account.user_id != user_id or account.status == "disconnected":
        raise HTTPException(404, "connection not found")
    results = sync_account(db, account, connectors[account.provider], cipher, llm, clock())
    return {
        "status": account.status,
        "threads_processed": len(results),
        "drafts_created": sum(1 for r in results if r.draft_id),
    }
