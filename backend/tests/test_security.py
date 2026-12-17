"""Production hardening: configuration checks, login lockout, session revocation, password change, headers."""
import base64
import os

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from tests.conftest import new_api

GOOD = {"secret_key": "s" * 20 + "x" * 30, "fingerprint_key": "f" * 48,
        "encryption_key": base64.urlsafe_b64encode(os.urandom(32)).decode()}


def test_production_refuses_weak_or_malformed_keys():
    Settings(environment="production", **GOOD)  # fine
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(environment="production", **{**GOOD, "secret_key": "change-me"})
    with pytest.raises(ValidationError, match="differ"):
        Settings(environment="production", **{**GOOD, "fingerprint_key": GOOD["secret_key"]})
    with pytest.raises(ValidationError, match="ENCRYPTION_KEY"):
        Settings(environment="development", **{**GOOD, "encryption_key": "not-a-fernet-key"})
    with pytest.raises(ValidationError, match="CORS"):
        Settings(environment="production", cors_origins="*", **GOOD)
    # development tolerates short keys (tests, local runs)
    Settings(environment="development", **{**GOOD, "secret_key": "dev"})


def test_production_defaults_are_closed(monkeypatch):
    for var in ("ALLOW_REGISTRATION", "ENABLE_API_DOCS", "LOG_FORMAT"):
        monkeypatch.delenv(var, raising=False)
    p = Settings(environment="production", **GOOD)
    assert p.api_docs_enabled is False and p.allow_registration is False and p.json_logs is True
    d = Settings(environment="development", **GOOD)
    assert d.api_docs_enabled is True and d.json_logs is False
    assert Settings(environment="production", enable_api_docs=True, **GOOD).api_docs_enabled is True
    # docker compose passes unset optional variables as empty strings: that means "default", not an error
    assert Settings(environment="production", enable_api_docs="", **GOOD).api_docs_enabled is False


def _login(client, email, password):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_account_is_locked_after_repeated_failures(client):
    api = new_api(client, "lockme", with_case=False)
    email = client.get("/api/auth/me", headers=api.h).json()["user"]["email"]
    limit = get_settings().login_max_failures_per_account
    for _ in range(limit):
        assert _login(client, email, "wrong-password-123").status_code == 401
    r = _login(client, email, "correct-horse-battery")
    assert r.status_code == 429 and "Retry-After" in r.headers  # even the right password is refused while locked
    # other accounts are not affected
    other = new_api(client, "notlocked", with_case=False)
    other_email = client.get("/api/auth/me", headers=other.h).json()["user"]["email"]
    assert _login(client, other_email, "correct-horse-battery").status_code == 200
    # unknown accounts fail the same way as wrong passwords (no account enumeration)
    assert _login(client, "nobody-here@example.com", "whatever-123").json()["detail"] == "Invalid email or password"


def test_password_change_ends_other_sessions(client):
    api = new_api(client, "pwchange", with_case=False)
    email = client.get("/api/auth/me", headers=api.h).json()["user"]["email"]
    old_headers = dict(api.h)
    bad = client.post("/api/auth/change-password", headers=api.h, json={"current_password": "nope-nope-nope", "new_password": "a-brand-new-secret"})
    assert bad.status_code == 400
    short = client.post("/api/auth/change-password", headers=api.h, json={"current_password": "correct-horse-battery", "new_password": "short"})
    assert short.status_code == 422
    r = client.post("/api/auth/change-password", headers=api.h, json={"current_password": "correct-horse-battery", "new_password": "a-brand-new-secret"})
    assert r.status_code == 200
    assert client.get("/api/auth/me", headers=old_headers).status_code == 401  # the old token is dead
    new_headers = {**old_headers, "Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=new_headers).status_code == 200
    assert _login(client, email, "correct-horse-battery").status_code == 401
    assert _login(client, email, "a-brand-new-secret").status_code == 200


def test_logout_everywhere_and_deactivation_revoke_tokens(client):
    owner = new_api(client, "revoker", with_case=False)
    assert client.post("/api/auth/logout-all", headers=owner.h).status_code == 204
    assert client.get("/api/auth/me", headers=owner.h).status_code == 401
    owner.token = _login(client, client_email(client, owner), "correct-horse-battery").json()["access_token"]

    m = client.post("/api/workspaces/current/members", headers=owner.h,
                    json={"email": "revoked-member@example.com", "full_name": "Member", "role": "analyst", "password": "member-password-1"})
    assert m.status_code == 201, m.text
    tok = _login(client, "revoked-member@example.com", "member-password-1").json()["access_token"]
    mh = {"Authorization": f"Bearer {tok}"}
    assert client.get("/api/auth/me", headers=mh).status_code == 200
    r = client.patch(f"/api/workspaces/current/members/{m.json()['member_id']}", headers=owner.h, json={"is_active": False})
    assert r.status_code == 200
    assert client.get("/api/auth/me", headers=mh).status_code == 401


def client_email(client, api):
    import jwt
    from app.db.session import SessionLocal
    from app.models import User
    sub = jwt.decode(api.token, options={"verify_signature": False})["sub"]
    with SessionLocal() as db:
        return db.get(User, __import__("uuid").UUID(sub)).email


def test_forged_and_malformed_tokens_are_rejected(client):
    import jwt
    api = new_api(client, "forger", with_case=False)
    claims = jwt.decode(api.token, options={"verify_signature": False})
    forged = jwt.encode(claims, "another-key-another-key-another-key", algorithm="HS256")
    for token in (forged, "garbage", jwt.encode({"sub": claims["sub"]}, get_settings().secret_key, algorithm="HS256")):
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_registration_closed_unless_enabled(client, monkeypatch):
    new_api(client, "first-exists", with_case=False)  # there is at least one user
    monkeypatch.setattr(get_settings(), "allow_registration", False)
    r = client.post("/api/auth/register", json={"email": "latecomer@example.com", "full_name": "Late", "password": "late-password-1",
                                                 "workspace_name": "late"})
    assert r.status_code == 403


def test_responses_carry_request_id_and_security_headers(client):
    api = new_api(client, "headers")
    r = client.get("/api/cases", headers={**api.h, "X-Request-ID": "abc12345-req"})
    assert r.headers["X-Request-ID"] == "abc12345-req"
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["Cache-Control"] == "no-store"
    assert "default-src 'none'" in r.headers["Content-Security-Policy"]
    generated = client.get("/api/health/live", headers={"X-Request-ID": "bad id!"}).headers["X-Request-ID"]
    assert generated != "bad id!" and len(generated) == 32
