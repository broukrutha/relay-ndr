"""Browser and phone notifications (Web Push) without a third-party account.

Implements message encryption (RFC 8291, aes128gcm) and server identification
(RFC 8292, VAPID). The identity key is derived from RELAY_SECRET_KEY, so there
is nothing extra to configure. The browser vendor's push service carries the
message but cannot read it.
"""

from __future__ import annotations

import base64
import json
import os
import re
import struct
import time
from urllib.parse import urlsplit

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from relay.notifications.delivery import Gone, Rejected, TryLater

CURVE = ec.SECP256R1()
CURVE_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
# A subscription's address comes from the browser, so Relay only ever posts to
# the push services of the browser vendors.
SERVICES = re.compile(
    r"(fcm\.googleapis\.com|[a-z0-9.-]+\.push\.services\.mozilla\.com|web\.push\.apple\.com"
    r"|[a-z0-9.-]+\.push\.apple\.com|[a-z0-9.-]+\.notify\.windows\.com)"
)
TTL_S = 24 * 3600


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _hkdf(salt: bytes, secret: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(secret)


def _raw(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def encrypt(text: bytes, browser_key: bytes, auth: bytes, *, sender=None, salt: bytes | None = None) -> bytes:
    """One encrypted push message for one browser."""
    sender = sender or ec.generate_private_key(CURVE)
    salt = salt or os.urandom(16)
    receiver = ec.EllipticCurvePublicKey.from_encoded_point(CURVE, browser_key)
    own = _raw(sender.public_key())
    shared = _hkdf(auth, sender.exchange(ec.ECDH(), receiver), b"WebPush: info\x00" + browser_key + own, 32)
    key = _hkdf(salt, shared, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, shared, b"Content-Encoding: nonce\x00", 12)
    sealed = AESGCM(key).encrypt(nonce, text + b"\x02", None)
    return salt + struct.pack("!IB", 4096, len(own)) + own + sealed


def check_subscription(endpoint: str, p256dh: str, auth: str) -> dict[str, str]:
    """The stored form of a browser's subscription, or ValueError."""
    parts = urlsplit(endpoint)
    if parts.scheme != "https" or parts.port not in (None, 443) or parts.username or not SERVICES.fullmatch(
        (parts.hostname or "").lower()
    ):
        raise ValueError("unknown push service")
    ec.EllipticCurvePublicKey.from_encoded_point(CURVE, unb64(p256dh))
    if len(unb64(auth)) != 16:
        raise ValueError("bad push keys")
    return {"endpoint": endpoint, "p256dh": p256dh, "auth": auth}


class WebPush:
    def __init__(self, secret_key: str, contact: str, *, transport: httpx.BaseTransport | None = None):
        seed = _hkdf(b"relay-web-push-v1", secret_key.strip().encode(), b"vapid", 48)
        self._key = ec.derive_private_key(int.from_bytes(seed) % (CURVE_ORDER - 1) + 1, CURVE)
        self.public_key = b64(_raw(self._key.public_key()))
        self._contact = contact
        self._transport = transport

    def token(self, audience: str) -> str:
        head = b64(b'{"typ":"JWT","alg":"ES256"}')
        body = b64(json.dumps({"aud": audience, "exp": int(time.time()) + 12 * 3600, "sub": self._contact}).encode())
        r, s = utils.decode_dss_signature(self._key.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256())))
        return f"{head}.{body}.{b64(r.to_bytes(32) + s.to_bytes(32))}"

    def verify(self, token: str) -> bool:
        head, body, signature = token.split(".")
        raw = unb64(signature)
        der = utils.encode_dss_signature(int.from_bytes(raw[:32]), int.from_bytes(raw[32:]))
        try:
            self._key.public_key().verify(der, f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
        except InvalidSignature:
            return False
        return True

    def send(self, target: dict[str, str], message: dict[str, str], *, topic: str) -> None:
        parts = urlsplit(target["endpoint"])
        sealed = encrypt(json.dumps(message, ensure_ascii=False).encode(), unb64(target["p256dh"]), unb64(target["auth"]))
        headers = {
            "Authorization": f"vapid t={self.token(f'{parts.scheme}://{parts.netloc}')}, k={self.public_key}",
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(TTL_S),
            "Urgency": "high",
            "Topic": topic[:32],
        }
        try:
            with httpx.Client(timeout=8, follow_redirects=False, transport=self._transport) as client:
                status = client.post(target["endpoint"], content=sealed, headers=headers).status_code
        except httpx.HTTPError as exc:
            raise TryLater(type(exc).__name__) from None
        if status in (404, 410):
            raise Gone("the browser cancelled it")
        if status == 429 or status >= 500:
            raise TryLater(f"HTTP {status}")
        if status >= 300:
            raise Rejected(f"HTTP {status}")
