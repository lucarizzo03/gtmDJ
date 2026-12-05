"""Verify Supabase-issued JWTs and expose the caller's user id."""

from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

_bearer = HTTPBearer(auto_error=False)


@dataclass
class JWTVerifier:
    """HS256 with the project's JWT secret, or asymmetric keys via the Supabase JWKS."""

    audience: str
    hs256_secret: str = ""
    jwks_url: str = ""
    _jwks_client: jwt.PyJWKClient | None = None

    def verify(self, token: str) -> dict:
        if self.hs256_secret:
            key = self.hs256_secret
            algorithms = ["HS256"]
        elif self.jwks_url:
            if self._jwks_client is None:
                self._jwks_client = jwt.PyJWKClient(self.jwks_url)
            key = self._jwks_client.get_signing_key_from_jwt(token).key
            algorithms = ["RS256", "ES256"]
        else:
            raise RuntimeError("Supabase auth is not configured")
        return jwt.decode(
            token,
            key,
            algorithms=algorithms,
            audience=self.audience,
            options={"require": ["sub", "exp"]},
        )


def get_verifier(request: Request) -> JWTVerifier:
    return request.app.state.verifier


def current_user_id(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    verifier: JWTVerifier = Depends(get_verifier),
) -> str:
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    try:
        claims = verifier.verify(creds.credentials)
    except jwt.PyJWTError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token") from e
    return claims["sub"]
