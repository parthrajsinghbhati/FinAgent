import base64
import csv
import io
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from finagent import auth
from finagent.reports import export_report, owned_run, spreadsheet_text


def test_session_signature_and_origin(monkeypatch):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    publishable = "pk_test_" + base64.urlsafe_b64encode(b"example.clerk.accounts.dev$").decode().rstrip("=")
    monkeypatch.setattr(auth.settings, "next_public_clerk_publishable_key", publishable)
    monkeypatch.setattr(auth.settings, "clerk_authorized_parties", "http://localhost:3000")
    monkeypatch.setattr(auth, "signing_keys", lambda _: SimpleNamespace(
        get_signing_key_from_jwt=lambda _: SimpleNamespace(key=private.public_key())
    ))
    now = datetime.now(timezone.utc)
    claims = dict(sub="user_test", sid="sess_test", iss="https://example.clerk.accounts.dev",
                  azp="http://localhost:3000", iat=now, nbf=now, exp=now + timedelta(minutes=1))

    def verify(payload, signing_key=private):
        token = jwt.encode(payload, signing_key, algorithm="RS256")
        return auth.current_owner(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))

    assert verify(claims) == "user_test"
    for invalid in ({**claims, "azp": "https://untrusted.example"}, {**claims, "sts": "pending"},
                    {**claims, "exp": now - timedelta(minutes=1)}, {**claims, "iss": "https://other.example"}):
        with pytest.raises(HTTPException) as exc:
            verify(invalid)
        assert exc.value.status_code == 401
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(HTTPException):
        verify(claims, other)


def test_missing_account_auth_fails_closed(monkeypatch):
    monkeypatch.setattr(auth.settings, "next_public_clerk_publishable_key", "")
    with pytest.raises(HTTPException) as exc:
        auth.current_owner(None)
    assert exc.value.status_code == 503


def test_private_report_query_checks_owner_and_published_state():
    db = MagicMock()
    db.scalar.return_value = None
    with pytest.raises(HTTPException) as exc:
        owned_run(db, "user_b", "run-a", published=True)
    assert exc.value.status_code == 404
    statement = db.scalar.call_args.args[0]
    assert "analysis_runs.owner_id" in str(statement)
    assert "user_b" in statement.compile().params.values()
    db.scalar.return_value = SimpleNamespace(status="running", result=None)
    with pytest.raises(HTTPException):
        owned_run(db, "user_a", "run-a", published=True)


def test_csv_pinned_citations_gaps_and_spreadsheet_safety():
    fact = {"id": 7, "value": "-12.50", "scale": "million", "period_start": "2026-07-01",
            "period_end": "2026-09-30", "basis": "US GAAP", "scope": "consolidated",
            "revision_id": 2, "locator": "table:1", "official_url": "https://example.com",
            "content_hash": "abc"}
    report = {"evidence_cutoff": "2026-10-30", "verified_facts": [fact],
              "findings": [{"metric": "profit", "label": "=malicious()", "value": "-12.50", "scale": "million",
                            "fact_ids": [7]}], "notes": [], "gaps": [{"reason": "period_mismatch"}]}
    request = dict(mode="historical", primary_issuer_id="issuer_test", baseline="yoy")
    rows = list(csv.DictReader(io.StringIO(export_report(report, request))))
    assert rows[0]["label"] == "'=malicious()"
    assert rows[0]["value"] == rows[0]["source_value"] == "-12.50"
    assert rows[0]["citation_id"] == "fact-7" and rows[0]["revision_id"] == "2"
    assert rows[1]["gap_reason"] == "period_mismatch"
    assert spreadsheet_text("  @formula") == "'  @formula"
