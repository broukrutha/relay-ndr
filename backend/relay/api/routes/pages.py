"""The customer's orders, the desk and the chat, with their static files."""

import json
import re
from functools import cache, lru_cache
from hashlib import sha256
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from relay.conversation import languages, templates
from relay.conversation.phrases import phrases
from relay.conversation.questions import WHY
from relay.integrations.sarvam import languages as sarvam

router = APIRouter()
WEB = Path(__file__).resolve().parents[2] / "web"
FOREVER = "public, max-age=31536000, s-maxage=31536000, immutable"  # the address changes with the content


class Assets(StaticFiles):
    """Page addresses carry a content hash, so browsers and the CDN may keep files."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = FOREVER
        return response


@lru_cache(maxsize=1)
def version() -> str:
    digest = sha256()
    for path in sorted(p for p in WEB.rglob("*") if p.is_file()):
        digest.update(path.name.encode() + path.read_bytes())
    for code in languages.supported():
        digest.update(words(code).encode())
    return digest.hexdigest()[:12]


@cache
def words(code: str) -> str:
    """Everything the chat page writes in one language, as JSON. Dates, parts of
    the day and the courier's note are worded as in Relay's own messages."""
    days, months, slots, comma = templates.calendar(code)
    said = templates.texts(code)
    noted = {reason: said[key] for reason, key in WHY.items()}
    data = {"days": days, "months": months, "slots": slots, "comma": comma, "noted": noted, "text": phrases(code)}
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


def language_list() -> list[dict]:
    """What the pages need to know about each language Relay answers in."""
    return [
        {
            "code": lang.code,
            "name": lang.name,
            "native": lang.native_name,
            "locale": lang.locale,
            "rtl": lang.rtl,
            "voice": sarvam.speaks(lang.code),
        }
        for lang in languages.supported().values()
    ]


# Everything the pages use comes from this server, except product pictures, which
# a brand may keep on its own https host. No other host can add a script, take
# the data or show the pages in a frame, and none learns which page asked.
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; media-src 'self' blob:; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "Permissions-Policy": "camera=(), geolocation=(self), microphone=(self)",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def page(request: Request, name: str, frames: tuple[str, ...] = (), **values: str) -> Response:
    """A page holds no case data, so a CDN may keep it until the next release.
    `frames`: the sites that may show it inside their own pages."""
    etag = f'"{version()}-{values.get("practice", "")}"'
    headers = {**HEADERS, "Cache-Control": "public, max-age=0, s-maxage=86400, must-revalidate", "ETag": etag}
    if frames:
        policy = headers["Content-Security-Policy"].replace("frame-ancestors 'none'", "frame-ancestors " + " ".join(frames))
        headers["Content-Security-Policy"] = policy
    if etag in request.headers.get("if-none-match", ""):
        return Response(status_code=304, headers=headers)
    html = (WEB / name).read_text(encoding="utf-8")
    for part in ("icons", "alerts"):
        html = html.replace("{{" + part + "}}", (WEB / "parts" / f"{part}.html").read_text(encoding="utf-8"))
    html = re.sub(r"\{\{i-([a-z]+)\}\}", r'<svg class="icon" aria-hidden="true"><use href="#i-\1"></use></svg>', html)
    data = json.dumps(language_list(), ensure_ascii=False).replace("<", "\\u003c")
    pause = str(request.app.state.settings.page_pause_minutes)
    for key, value in {"version": version(), "languages": data, "words": words("en"), "pause": pause, **values}.items():
        html = html.replace("{{" + key + "}}", value)
    return HTMLResponse(html, headers=headers)


@router.get("/")
def my_orders(request: Request):
    """The customer's side, as in the company's app, with a demo account. A real
    company shows this in its own app (docs/your-app.md), so staff sign in here."""
    if not request.app.state.public_demo:
        return RedirectResponse("/ops")
    return page(request, "orders.html")


@router.get("/guide")
def guide(request: Request):
    """What to try in the demo, step by step. A company's own server has no demo."""
    if not request.app.state.public_demo:
        raise HTTPException(404)
    evaluation = "" if request.app.state.settings.enable_eval_endpoints else " hidden"
    return page(request, "guide.html", evaluation=evaluation)


@router.get("/desk")
@router.get("/ops")
def desk(request: Request):
    """/desk is the open practice desk where one is offered, else the sign-in.
    Without OPS_TOKEN there is no staff desk to sign in to, only the open one."""
    open_desk = request.app.state.public_demo
    practice = open_desk and request.url.path == "/desk"
    if open_desk and not practice and not request.app.state.settings.ops_token:
        return RedirectResponse("/desk")
    return page(
        request,
        "desk.html",
        practice="true" if practice else "false",
        publicDemo="true" if request.app.state.public_demo else "false",
        alertsTitle="Desk alerts",
        alertsText="Hear about a case the moment it needs a person, or when a customer answers your team.",
    )


@router.get("/chat")
def chat(request: Request):
    """The key is in the address after #, which browsers never send. The page
    writes its own text, in the language of the conversation. It may stand
    inside the company's own pages, and nobody else's."""
    frames = ("'self'", *request.app.state.settings.app_origins)
    elsewhere = "" if request.app.state.public_demo else "hidden"  # "/" is the customer's side only in the demo
    return page(request, "chat.html", frames=frames, elsewhere=elsewhere, alertsTitle="", alertsText="")


@router.get("/embed.js")
def embed() -> FileResponse:
    """What a company's page loads to open the chat. The address never changes,
    so browsers ask again after an hour."""
    headers = {"Cache-Control": "public, max-age=3600", "Cross-Origin-Resource-Policy": "cross-origin", "X-Content-Type-Options": "nosniff"}
    return FileResponse(WEB / "embed.js", media_type="text/javascript", headers=headers)


@router.get("/chat/words/{code}")
def chat_words(code: str) -> Response:
    if code not in languages.supported():
        raise HTTPException(404)
    return Response(words(code), media_type="application/json", headers={"Cache-Control": FOREVER})


@router.get("/sw.js")
def notifications_worker() -> FileResponse:
    """Shows notifications while the pages are closed. It has to live at the top."""
    return FileResponse(WEB / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(WEB / "icon-192.png", headers={"Cache-Control": "public, max-age=86400"})
