"""The product page, the desk and the customer chat, with their static files."""

import json
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from relay.conversation import languages
from relay.integrations.sarvam import languages as sarvam

router = APIRouter()
WEB = Path(__file__).resolve().parents[2] / "web"


class Assets(StaticFiles):
    """Page addresses carry a content hash, so browsers and the CDN may keep files."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "public, max-age=31536000, s-maxage=31536000, immutable"
        return response


@lru_cache(maxsize=1)
def version() -> str:
    digest = sha256()
    for path in sorted(p for p in WEB.rglob("*") if p.is_file()):
        digest.update(path.name.encode() + path.read_bytes())
    return digest.hexdigest()[:12]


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


def page(name: str, **values: str) -> HTMLResponse:
    html = (WEB / name).read_text(encoding="utf-8")
    data = json.dumps(language_list(), ensure_ascii=False).replace("<", "\\u003c")
    for key, value in {"version": version(), "languages": data, **values}.items():
        html = html.replace("{{" + key + "}}", value)
    return HTMLResponse(html, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.get("/")
def home():
    samples = (WEB / "samples.json").read_text(encoding="utf-8").replace("<", "\\u003c")
    return page("home.html", samples=samples)


@router.get("/desk")
@router.get("/ops")
@router.get("/chat")
def desk(request: Request):
    """/desk is the open practice desk where one is offered, else the sign-in."""
    practice = getattr(request.app.state, "public_demo", False) and (
        request.url.path == "/desk" or request.url.query == "practice"
    )
    return page("desk.html", practice="true" if practice else "false")
