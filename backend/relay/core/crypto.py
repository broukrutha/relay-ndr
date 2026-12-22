"""Secret handling: tenant TMS keys and customer PII are encrypted at rest.

Tenant identity is an HMAC of the TMS key, so the raw key is never used as a
lookup value and never stored in clear.

RELAY_SECRET_KEY may be a Fernet key (44 url-safe base64 characters) or any
random string of at least 32 characters, from which a Fernet key is derived.
Keep it stable: changing it makes stored tenant keys and PII unreadable.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from typing import Any

from cryptography.fernet import Fernet

MIN_SECRET_CHARS = 32


class SecretKeyError(ValueError):
    """RELAY_SECRET_KEY has the wrong shape. The message never contains the value."""


def fernet_key(secret_key: str) -> bytes:
    raw = secret_key.strip().encode()
    try:
        if len(base64.urlsafe_b64decode(raw)) == 32 and len(raw) == 44:
            return raw
    except (binascii.Error, ValueError):
        pass
    if len(secret_key.strip()) < MIN_SECRET_CHARS:
        raise SecretKeyError(
            f"RELAY_SECRET_KEY must be a Fernet key or a random string of at least {MIN_SECRET_CHARS} characters"
        )
    return base64.urlsafe_b64encode(hashlib.sha256(b"relay-fernet-v1:" + raw).digest())


class Vault:
    def __init__(self, secret_key: str):
        self._fernet = Fernet(fernet_key(secret_key))
        self._mac_key = hashlib.sha256(b"relay-tenant-fingerprint:" + secret_key.encode()).digest()

    def fingerprint(self, value: str) -> str:
        return hmac.new(self._mac_key, value.encode(), hashlib.sha256).hexdigest()

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode()).decode()

    def decrypt(self, token: str) -> str:
        return self._fernet.decrypt(token.encode()).decode()

    def encrypt_json(self, value: Any) -> str:
        return self.encrypt(json.dumps(value, ensure_ascii=False, sort_keys=True))

    def decrypt_json(self, token: str) -> Any:
        return json.loads(self.decrypt(token))
