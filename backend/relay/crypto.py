"""Secret handling: tenant TMS keys and customer PII are encrypted at rest.

Tenant identity is an HMAC of the TMS key, so the raw key is never used as a
lookup value and never stored in clear.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

from cryptography.fernet import Fernet


class Vault:
    def __init__(self, secret_key: str):
        self._fernet = Fernet(secret_key.encode())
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
