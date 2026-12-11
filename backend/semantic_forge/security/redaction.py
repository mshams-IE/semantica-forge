"""Keep secrets out of logs, audit details and API responses."""
from __future__ import annotations

import re
from typing import Any

SECRET_PARTS = ("password", "secret", "token", "api_key", "apikey", "credential", "private_key", "pass")
_URL_CREDS = re.compile(r"(?P<scheme>[a-z][a-z0-9+.-]*://)(?P<user>[^:/@\s]+):(?P<pw>[^@/\s]+)@", re.IGNORECASE)


def is_secret_name(name: str) -> bool:
    n = name.lower()
    return any(p in n for p in SECRET_PARTS)


def scrub_text(text: str, secrets: set[str] | None = None) -> str:
    out = _URL_CREDS.sub(lambda m: f"{m['scheme']}{m['user']}:***@", text)
    for value in sorted(secrets or (), key=len, reverse=True):
        if value and len(value) >= 4:
            out = out.replace(value, "***")
    return out


def redact(value: Any, secrets: set[str] | None = None) -> Any:
    if isinstance(value, dict):
        return {k: ("***" if is_secret_name(str(k)) and v not in (None, "") else redact(v, secrets)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v, secrets) for v in value]
    if isinstance(value, str):
        return scrub_text(value, secrets)
    return value
