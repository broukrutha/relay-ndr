"""Standalone fake TMS over HTTP, for local demos and docker compose.

    python -m relay.simulators.faketms.server --host 127.0.0.1 --port 8100 --seed 20

With --seed N > 0 one sandbox tenant with N synthetic NDRs is created at
startup and its key is printed as FAKE_TMS_API_KEY=... . Like the real
sandbox, every tenant created through POST /v1/sandbox/tenants gets its own
synthetic NDRs (--tenant-ndrs, default 120) with its own AWB prefix.

This is a local stand-in, not the Dellivery TMS.
"""

from __future__ import annotations

import argparse
import itertools
import json
import threading

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from relay.core.clock import Clock, SystemClock
from relay.simulators.faketms.core import FakeTmsCore
from relay.simulators.faketms.synthetic import seed_tenant

METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]


def create_app(
    core: FakeTmsCore | None = None,
    *,
    clock: Clock | None = None,
    tenant_ndrs: int = 120,
) -> Starlette:
    clock = clock or SystemClock()
    core = core or FakeTmsCore(clock)
    counter = itertools.count(1)
    lock = threading.Lock()

    async def dispatch(request: Request) -> JSONResponse:
        body = None
        raw = await request.body()
        if raw:
            try:
                body = json.loads(raw)
            except ValueError:
                return JSONResponse({"error": {"code": "BAD_JSON", "message": "invalid JSON"}}, status_code=400)
        headers = {k.lower(): v for k, v in request.headers.items()}
        status, extra, payload = core.handle(
            request.method, request.url.path, dict(request.query_params), headers, body
        )
        if (
            request.method == "POST"
            and request.url.path == "/v1/sandbox/tenants"
            and status == 201
            and tenant_ndrs
        ):
            with lock:
                n = next(counter)
            seed_tenant(
                core,
                payload["api_key"],
                tenant_ndrs,
                clock=clock,
                seed=1000 + n,
                awb_prefix=f"T{n:02d}AWB",
                ndr_prefix=f"T{n:02d}NDR",
            )
            payload["ndr_events"] = tenant_ndrs
        return JSONResponse(payload, status_code=status, headers=extra)

    app = Starlette(routes=[Route("/{path:path}", dispatch, methods=METHODS)])
    app.state.core = core
    return app


def main(argv: list[str] | None = None) -> None:
    import uvicorn

    parser = argparse.ArgumentParser(description="Run the local fake TMS.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument(
        "--seed", type=int, default=0, help="create one tenant with N synthetic NDRs at startup"
    )
    parser.add_argument(
        "--tenant-ndrs", type=int, default=120, help="NDRs seeded for each tenant created via the API"
    )
    parser.add_argument("--rate-limit", type=int, default=None, help="requests per minute per key, e.g. 30")
    args = parser.parse_args(argv)

    clock = SystemClock()
    core = FakeTmsCore(clock, rate_limit_per_minute=args.rate_limit)
    if args.seed > 0:
        key = core.create_tenant("startup")
        seed_tenant(core, key, args.seed, clock=clock, awb_prefix="T00AWB", ndr_prefix="T00NDR")
        print(f"FAKE_TMS_API_KEY={key}", flush=True)
    app = create_app(core, clock=clock, tenant_ndrs=args.tenant_ndrs)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
