"""The product page, the desk and the customer chat, with their static files."""

import json
import re
from functools import cache, lru_cache
from hashlib import sha256
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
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
    "Permissions-Policy": "camera=(), geolocation=(), microphone=(self)",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def page(request: Request, name: str, **values: str) -> Response:
    """A page holds no case data, so a CDN may keep it until the next release."""
    etag = f'"{version()}-{values.get("practice", "")}"'
    headers = {**HEADERS, "Cache-Control": "public, max-age=0, s-maxage=86400, must-revalidate", "ETag": etag}
    if etag in request.headers.get("if-none-match", ""):
        return Response(status_code=304, headers=headers)
    html = (WEB / name).read_text(encoding="utf-8")
    for part in ("icons", "alerts", "doorway", "kolam"):
        html = html.replace("{{" + part + "}}", (WEB / "parts" / f"{part}.html").read_text(encoding="utf-8"))
    html = re.sub(r"\{\{i-([a-z]+)\}\}", r'<svg class="icon" aria-hidden="true"><use href="#i-\1"></use></svg>', html)
    data = json.dumps(language_list(), ensure_ascii=False).replace("<", "\\u003c")
    for key, value in {"version": version(), "languages": data, "words": words("en"), **values}.items():
        html = html.replace("{{" + key + "}}", value)
    return HTMLResponse(html, headers=headers)


@router.get("/")
def home(request: Request):
    samples = (WEB / "samples.json").read_text(encoding="utf-8").replace("<", "\\u003c")
    public = request.app.state.public_demo
    return page(
        request, "home.html", samples=samples,
        demoButton="Try demo" if public else "Sign in",
        demoAction="Open demo desk" if public else "Open desk",
        demoNote="No sign-in needed. Try both sides of a delivery." if public else "",
        demoFooter="The demo uses sample shipments and needs no account." if public else "Sign in with your staff account.",
    )


@router.get("/desk")
@router.get("/ops")
def desk(request: Request):
    """/desk is the open practice desk where one is offered, else the sign-in."""
    practice = request.app.state.public_demo and request.url.path == "/desk"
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
    writes its own text, in the language of the conversation."""
    return page(request, "chat.html", alertsTitle="", alertsText="")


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
