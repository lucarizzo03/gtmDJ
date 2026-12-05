"""Decrypt, refresh and persist provider tokens."""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.connectors.base import AccountRef, AuthExpiredError, Connector, TokenBundle
from app.crypto import TokenCipher
from app.models import ConnectedAccount

# Refresh when this close to expiry. IG long-lived tokens last 60 days.
REFRESH_MARGIN = {"gmail": timedelta(minutes=5), "instagram": timedelta(days=7)}


def store_tokens(account: ConnectedAccount, cipher: TokenCipher, tokens: TokenBundle) -> None:
    account.access_token_enc = cipher.encrypt(tokens.access_token)
    if tokens.refresh_token:
        account.refresh_token_enc = cipher.encrypt(tokens.refresh_token)
    account.token_expires_at = tokens.expires_at
    if tokens.scopes:
        account.scopes = tokens.scopes


def account_ref(db: Session, account: ConnectedAccount, connector: Connector,
                cipher: TokenCipher, now: datetime) -> AccountRef:
    access = cipher.decrypt(account.access_token_enc)
    margin = REFRESH_MARGIN.get(account.provider, timedelta(minutes=5))
    if account.token_expires_at and account.token_expires_at - now <= margin:
        refresh = cipher.decrypt(account.refresh_token_enc) if account.refresh_token_enc else None
        try:
            fresh = connector.refresh(refresh, access)
        except AuthExpiredError:
            account.status = "error"
            account.last_error = "Access expired. Reconnect this account."
            db.commit()
            raise
        if fresh is not None:
            store_tokens(account, cipher, fresh)
            access = fresh.access_token
            db.commit()
    return AccountRef(external_id=account.external_id, handle=account.handle, access_token=access)
