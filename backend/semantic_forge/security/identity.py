"""Who is asking: verified identity and application roles.

The username Semantic Forge acts for always comes from a verified source — never from a
request body, query parameter or an agent's claim:

* ``local``: one configured user (demo and local development only).
* ``proxy_header``: a trusted reverse proxy in front of the app (Cloudera AI Workbench
  application authentication, or the customer's gateway) sets the user header. The app
  must only be reachable through that proxy; ``SF_TRUSTED_PROXY_SECRET`` adds a shared
  secret the proxy must send so a direct request cannot forge the header.
* ``jwt``: a bearer JWT signed by the identity provider, verified against its JWKS
  (issuer, audience, expiry). The raw token is kept on the identity so Helios can run
  queries in ``token`` identity mode with the caller's own credential.
"""
from __future__ import annotations

import hmac
import logging
from dataclasses import dataclass, field
from enum import Enum

from fastapi import HTTPException, Request, status

from semantic_forge.app_settings import AppSettings, AuthMode

log = logging.getLogger(__name__)


class Role(str, Enum):
    ADMIN = "admin"          # configure and operate
    MODELER = "modeler"      # run discovery, edit proposals, build products
    REVIEWER = "reviewer"    # approve, reject, publish
    CONSUMER = "consumer"    # ask questions, browse the catalog


ROLE_LABELS = {Role.ADMIN: "Administrator", Role.MODELER: "Semantic modeler",
               Role.REVIEWER: "Reviewer", Role.CONSUMER: "Consumer"}


@dataclass(frozen=True)
class Identity:
    username: str
    roles: frozenset[Role]
    method: str
    token: str | None = field(default=None, repr=False, compare=False)  # never logged or returned

    def has(self, *roles: Role) -> bool:
        return Role.ADMIN in self.roles or any(r in self.roles for r in roles)


class Authenticator:
    def __init__(self, settings: AppSettings):
        self.settings = settings
        self._jwks = None
        if settings.auth_mode is AuthMode.JWT and settings.jwt_jwks_url:
            import jwt
            self._jwks = jwt.PyJWKClient(settings.jwt_jwks_url, cache_keys=True)

    def username(self, request: Request) -> tuple[str, str, str | None]:
        """(username, method, raw token) for a request, or 401."""
        s = self.settings
        if s.auth_mode is AuthMode.LOCAL:
            return s.local_user, "local", None
        if s.auth_mode is AuthMode.PROXY_HEADER:
            if s.trusted_proxy_secret:
                sent = request.headers.get("X-SF-Proxy-Secret", "")
                if not hmac.compare_digest(sent, s.trusted_proxy_secret.get_secret_value()):
                    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "request did not come through the trusted proxy")
            user = request.headers.get(s.trusted_user_header or "", "").strip()
            if not user:
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not signed in")
            return user, "proxy_header", None
        if s.auth_mode is AuthMode.JWT:
            auth = request.headers.get("Authorization", "")
            if not auth.lower().startswith("bearer "):
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, "bearer token required",
                                    headers={"WWW-Authenticate": "Bearer"})
            token = auth[7:].strip()
            return self.verify_jwt(token), "jwt", token
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "authentication is not configured")

    def verify_jwt(self, token: str) -> str:
        import jwt
        s = self.settings
        try:
            key = self._jwks.get_signing_key_from_jwt(token).key  # type: ignore[union-attr]
            claims = jwt.decode(token, key, algorithms=["RS256", "RS384", "RS512", "ES256", "ES384"],
                                audience=s.jwt_audience, issuer=s.jwt_issuer,
                                options={"require": ["exp", "iat"], "verify_aud": bool(s.jwt_audience)})
        except Exception as exc:  # noqa: BLE001 - any verification failure is a 401
            log.info("JWT rejected: %s", type(exc).__name__)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or expired token",
                                headers={"WWW-Authenticate": "Bearer"}) from None
        user = claims.get(s.jwt_username_claim)
        if not user or not isinstance(user, str):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"token has no {s.jwt_username_claim} claim")
        return user
