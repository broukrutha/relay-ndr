"""ASGI entry point for serverless hosting (Vercel).

The real application is built on the first request rather than at import
time, so a missing setting or a database that is still waking up produces a
clear JSON 503 (naming the variable, never a value) instead of a crashed
function. Initialisation is retried on later requests.

On startup it applies database migrations under an advisory lock when
RELAY_AUTO_MIGRATE is on (the default on Vercel).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

import anyio

from relay.core.config import ConfigError, load_settings
from relay.core.crypto import SecretKeyError
from relay.core.privacy import configure_logging

log = logging.getLogger("relay.serverless")
RETRY_AFTER_S = 5.0


class LazyApp:
    def __init__(self) -> None:
        self._app: Any = None
        self._lock = threading.Lock()
        self._failed_at: float | None = None  # by the uptime clock, which starts at zero on a fresh machine
        self._problem: dict[str, Any] | None = None

    def _initialise(self) -> None:
        from relay.api.app import create_app
        from relay.conversation.warmup import warm_up
        from relay.db.migrate import upgrade_to_head

        configure_logging()
        try:
            settings = load_settings()
        except ConfigError as exc:
            self._problem = {"error": "configuration incomplete", "problems": exc.problems}
            raise
        try:
            if settings.auto_migrate:
                upgrade_to_head(settings.migration_database_url or settings.database_url)
            self._app = create_app(settings, public_demo=True)
        except SecretKeyError as exc:  # our own message: names the variable, never the value
            self._problem = {"error": "configuration invalid", "problems": [str(exc)]}
            raise
        except ValueError as exc:
            # Library ValueErrors can quote their input (a malformed DATABASE_URL
            # echoes the text it read as a port, which may be the password).
            self._problem = {"error": "configuration invalid", "problems": [type(exc).__name__]}
            raise
        except Exception as exc:
            # Never include the exception text: driver errors can echo the URL.
            self._problem = {"error": "database unavailable", "problems": [type(exc).__name__]}
            raise
        self._problem = None
        threading.Thread(target=warm_up, name="warm-up", daemon=True).start()

    def _ensure(self) -> Any:
        if self._app is not None:
            return self._app
        with self._lock:
            rested = self._failed_at is None or time.monotonic() - self._failed_at >= RETRY_AFTER_S
            if self._app is None and rested:
                try:
                    self._initialise()
                except Exception:  # noqa: BLE001 - reported to the caller as a 503
                    self._failed_at = time.monotonic()
                    log.warning("RELAY initialisation failed: %s", (self._problem or {}).get("error"))
        return self._app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        # Initialisation does blocking I/O (migrations); keep it off the event loop.
        app = self._app if self._app is not None else await anyio.to_thread.run_sync(self._ensure)
        if app is not None:
            await app(scope, receive, send)
            return
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1013})
            return
        body = json.dumps({"status": "unavailable", **(self._problem or {"error": "starting"})}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 503,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"retry-after", str(int(RETRY_AFTER_S)).encode()),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


app = LazyApp()
