from datetime import timedelta

import pytest
from cryptography.fernet import Fernet

from app.crypto import TokenCipher
from app.oauth_state import make_state, read_state
from tests.conftest import NOW, auth, make_token

SECRET = "state-secret-state-secret-state-secret"


def test_token_cipher_round_trip_and_ciphertext_differs():
    c = TokenCipher(Fernet.generate_key().decode())
    enc = c.encrypt("ya29.secret")
    assert enc != "ya29.secret"
    assert c.decrypt(enc) == "ya29.secret"


def test_token_cipher_rejects_wrong_key():
    enc = TokenCipher(Fernet.generate_key().decode()).encrypt("x")
    with pytest.raises(ValueError):
        TokenCipher(Fernet.generate_key().decode()).decrypt(enc)


def test_token_cipher_requires_key():
    with pytest.raises(ValueError):
        TokenCipher("")


def test_oauth_state_round_trip():
    s = make_state(SECRET, "user-a", "gmail", NOW)
    assert read_state(SECRET, s, "gmail", NOW + timedelta(minutes=5)) == "user-a"


def test_oauth_state_rejects_wrong_provider_tampering_and_expiry():
    s = make_state(SECRET, "user-a", "gmail", NOW)
    with pytest.raises(ValueError):
        read_state(SECRET, s, "instagram", NOW)
    with pytest.raises(ValueError):
        read_state("another-secret-another-secret-another", s, "gmail", NOW)
    with pytest.raises(ValueError):
        read_state(SECRET, s, "gmail", NOW + timedelta(minutes=16))


def test_api_requires_bearer_token(client):
    assert client.get("/me/profile").status_code == 401


def test_api_rejects_bad_tokens(client):
    for token in (
        make_token("user-a", secret="wrong-secret-wrong-secret-wrong-secret"),
        make_token("user-a", aud="anon"),
        make_token("user-a", exp_delta=timedelta(minutes=-5)),
        "not-a-jwt",
    ):
        r = client.get("/me/profile", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 401, token


def test_api_accepts_valid_token(client):
    r = client.get("/me/profile", headers=auth("user-a"))
    assert r.status_code == 200
    assert r.json()["user_id"] == "user-a"


def test_health(client):
    assert client.get("/health").json() == {"ok": True}
