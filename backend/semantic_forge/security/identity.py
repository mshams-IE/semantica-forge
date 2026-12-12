"""Who is asking: verified identity and application roles.

The username Semantic Forge acts for always comes from a verified source — never from a
request body, query parameter or an agent's claim:

* ``workbench`` (default on Cloudera AI Workbench): the Workbench application proxy
  authenticates the user and injects ``Remote-User`` and ``Remote-User-Perm`` (RO, RW or
  Unauthorized). The app listens on 127.0.0.1 behind that proxy, so the header cannot be
  supplied from outside. ``Unauthorized`` is refused.
* ``local``: one configured user (local development only).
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

from semantic_forge.app_settings import WORKBENCH_PERM_HEADER, WORKBENCH_USER_HEADER, AppSettings, AuthMode

log = logging.getLogger(__name__)


class Role(str, Enum):
    ADMIN = "admin"          # configure and operate
    MODELER = "modeler"      # run discovery, edit proposals, build products
    REVIEWER = "reviewer"    # approve, reject, publish
    CONSUMER = "consumer"    # ask questions, browse the catalog
    PRESENTER = "presenter"  # open the Demo workspace and run the demo story there (synthetic data only)


ROLE_LABELS = {Role.ADMIN: "Administrator", Role.MODELER: "Semantic modeler",
               Role.REVIEWER: "Reviewer", Role.CONSUMER: "Consumer", Role.PRESENTER: "Demo presenter"}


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
        if s.auth_mode is AuthMode.WORKBENCH:
            user = request.headers.get(WORKBENCH_USER_HEADER, "").strip()
            perm = request.headers.get(WORKBENCH_PERM_HEADER, "").strip().upper()
            if not user:
                if s.mode.value == "demo":
                    # Demo mode only: no proxy header (e.g. an older Workbench) → act as the deployer, logged once.
                    if not getattr(self, "_warned_no_header", False):
                        log.warning("no %s header from the Workbench proxy; demo mode signs everyone in as %s", WORKBENCH_USER_HEADER, s.local_username)
                        self._warned_no_header = True
                    return s.local_username, "workbench-fallback", None
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not signed in through Cloudera AI Workbench")
            if perm == "UNAUTHORIZED":
                raise HTTPException(status.HTTP_403_FORBIDDEN, "Workbench reports no access to this project for you")
            return user, "workbench", None
        if s.auth_mode is AuthMode.LOCAL:
            return s.local_username, "local", None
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


def workbench_permission(request: Request) -> str | None:
    """RO / RW from the Workbench proxy, if present (used for the first-administrator rule)."""
    v = request.headers.get(WORKBENCH_PERM_HEADER, "").strip().upper()
    return v or None
