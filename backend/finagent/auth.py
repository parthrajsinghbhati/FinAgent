"""Authenticate Clerk session tokens against the configured application's JWKS."""

import base64
from functools import lru_cache
from typing import Annotated
from urllib.parse import urlsplit

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from finagent.config import settings

bearer = HTTPBearer(auto_error=False)


@lru_cache(maxsize=4)
def clerk_issuer(publishable_key: str) -> str:
    prefix, environment, encoded = publishable_key.split("_", 2)
    if prefix != "pk" or environment not in {"test", "live"}:
        raise ValueError("Invalid Clerk publishable key")
    host = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
    if not host.endswith("$"):
        raise ValueError("Invalid Clerk publishable key")
    issuer = "https://" + host[:-1]
    parsed = urlsplit(issuer)
    if not parsed.hostname or parsed.netloc != parsed.hostname or parsed.path or parsed.query or parsed.fragment:
        raise ValueError("Invalid Clerk issuer")
    return issuer


@lru_cache(maxsize=4)
def signing_keys(issuer: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(issuer + "/.well-known/jwks.json", timeout=5)


def verify_session(token: str) -> str:
    issuer = clerk_issuer(settings.next_public_clerk_publishable_key)
    key = signing_keys(issuer).get_signing_key_from_jwt(token)
    claims = jwt.decode(
        token, key.key, algorithms=["RS256"], issuer=issuer,
        options={"require": ["sub", "sid", "iss", "exp", "nbf", "iat", "azp"], "verify_aud": False},
        leeway=5,
    )
    authorized = {origin.strip() for origin in settings.clerk_authorized_parties.split(",") if origin.strip()}
    if claims["azp"] not in authorized or claims.get("sts") == "pending":
        raise jwt.InvalidTokenError("Invalid session origin or status")
    if not isinstance(claims["sub"], str) or not claims["sub"].startswith("user_") or len(claims["sub"]) > 128:
        raise jwt.InvalidTokenError("Invalid session subject")
    return claims["sub"]


def current_owner(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> str:
    if not settings.next_public_clerk_publishable_key:
        raise HTTPException(503, "Account authentication is not configured.")
    if credentials is None:
        raise HTTPException(401, "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"})
    try:
        return verify_session(credentials.credentials)
    except (jwt.PyJWTError, ValueError, UnicodeError):
        raise HTTPException(401, "Invalid or expired session.", headers={"WWW-Authenticate": "Bearer"}) from None


Owner = Annotated[str, Depends(current_owner)]
