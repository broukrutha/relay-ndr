"""Permit only Relay's production maintenance workflow to advance due work."""

import os

import jwt
from fastapi import HTTPException

ISSUER = "https://token.actions.githubusercontent.com"
AUDIENCE = "relay-ndr-maintenance"
WORKFLOW = "broukrutha/relay-ndr/.github/workflows/maintenance.yml@refs/heads/main"
KEYS = jwt.PyJWKClient(ISSUER + "/.well-known/jwks", timeout=8)


def authorize_scheduler(authorization: str) -> None:
    # A fork or a self-hosted install must never trust this repository by default.
    if (
        os.getenv("VERCEL_PROJECT_ID") != "prj_rtnEr5gqwndBNqggBtJCHSteatlt"
        or os.getenv("VERCEL_ENV") != "production"
    ):
        raise HTTPException(404)
    token = authorization.removeprefix("Bearer ")
    denied = HTTPException(401, detail="invalid scheduler identity")
    if token == authorization or len(token) > 16384:
        raise denied
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not header.get("kid"):
            raise denied
        # Keep the issuer fixed. Unknown key IDs cannot force a cache refresh.
        key = next((k for k in KEYS.get_signing_keys() if k.key_id == header["kid"]), None)
        if key is None:
            raise denied
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["exp", "iat", "nbf"], "strict_aud": True},
        )
    except jwt.PyJWKClientConnectionError:
        raise HTTPException(503, detail="scheduler identity unavailable") from None
    except jwt.PyJWTError:
        raise denied from None
    if (
        claims.get("repository_id") != "1505789525"
        or claims.get("workflow_ref") != WORKFLOW
        or claims.get("ref") != "refs/heads/main"
        or claims.get("event_name") not in ("schedule", "workflow_dispatch")
    ):
        raise denied
