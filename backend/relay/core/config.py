"""Runtime settings, read once from the environment.

Works the same locally (Docker Compose, Makefile) and on Vercel. On Vercel the
platform sets VERCEL=1 and the Neon integration provides DATABASE_URL (pooled)
and DATABASE_URL_UNPOOLED; plain postgres:// URLs are accepted.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

# The challenge's hosted TMS sandbox. Used as the default only on Vercel, where
# a local simulator cannot exist; locally the default stays the fake TMS.
SANDBOX_TMS_URL = "https://d2fx6o52qv8n2b.cloudfront.net"
LOCAL_TMS_URL = "http://127.0.0.1:8100"
LOCAL_URL = "http://localhost:8000"
LOCAL_DATABASE_URL = "postgresql+psycopg://postgres@/relay?host=/tmp"
SIMULATOR_HOSTS = frozenset({"localhost", "127.0.0.1", "faketms", "tms.test"})
STOP_ACK_MODES = ("silent", "confirm_once")
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"


class ConfigError(Exception):
    """Required settings are missing or invalid. Carries variable NAMES only."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def _bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def normalize_database_url(url: str) -> str:
    """Accept the URL shapes hosting providers hand out and select psycopg 3."""
    url = url.strip()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def _first_env(*names: str) -> str | None:
    for name in names:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def tms_mode(base_url: str) -> str:
    """simulator | sandbox | custom: decides whether demo tooling may run."""
    host = (urlsplit(base_url).hostname or "").lower()
    if host in SIMULATOR_HOSTS:
        return "simulator"
    if host == urlsplit(SANDBOX_TMS_URL).hostname:
        return "sandbox"
    return "custom"


@dataclass(frozen=True)
class Settings:
    database_url: str
    secret_key: str
    tms_base_url: str
    enable_eval_endpoints: bool = False
    ops_token: str | None = None
    # The company's own app: the key its server uses, and the web addresses that
    # may show the chat inside their pages.
    app_key: str | None = field(default=None, repr=False)
    app_origins: tuple[str, ...] = ()
    tms_timeout_s: float = 5.0  # the sandbox answers in under a second; a lost answer costs all of it
    lease_seconds: int = 30
    action_max_attempts: int = 8
    eval_write_deadline_s: float = 45.0  # a request then ends inside a minute, whatever the TMS does
    eval_rate_wait_s: float = 61.0  # when the TMS says how long to wait: its limit is counted per minute
    tenant_key_ttl_hours: int = 72
    # Language understanding: "offline-rules" (deterministic, no network), or "ai":
    # a language model helps with what the rules cannot read, and sees no personal
    # data. "sarvam" is the older name for "ai". Which company answers depends on
    # the keys: see language_models.
    model_mode: str = "offline-rules"
    llm_provider: str = "groq"  # asked first when both keys are set; "sarvam" puts Sarvam first
    groq_api_key: str | None = field(default=None, repr=False)
    groq_model: str = DEFAULT_GROQ_MODEL
    groq_base_url: str = "https://api.groq.com/openai/v1"
    sarvam_api_key: str | None = field(default=None, repr=False)
    sarvam_base_url: str = "https://api.sarvam.ai"
    sarvam_timeout_s: float = 8.0
    model_daily_limit: int = 500  # messages read by the model in 24 hours
    # Servers that help two devices to find each other for an operator's own call
    maps_url: str = ""  # turns a position into an address; empty: only the exact place is kept
    ola_maps_key: str | None = field(default=None, repr=False)  # the address forms then ask Ola Maps first
    ice_servers: tuple[dict[str, str], ...] = ({"urls": "stun:stun.l.google.com:19302"},)
    call_daily_limit: int = 60  # calls in 24 hours that may use the speech service; later ones use the browser's own
    # STOP handling. "silent" honours the strict brief (default); "confirm_once"
    # sends one acknowledgement and nothing more (the sample gold behaviour).
    stop_acknowledgement: str = "silent"
    # Minutes of silence before the single reminder, then before handing to ops.
    reminder_after_minutes: int = 30
    escalate_after_minutes: int = 60
    # Before a new customer turn, how long to spend finishing an earlier write
    # that is still unconfirmed (serverless deployments have no resident worker).
    recovery_deadline_s: float = 8.0
    # In a live chat, how long to wait for the TMS before telling the customer
    # that the change is being confirmed. The result then appears by itself.
    chat_write_deadline_s: float = 6.0
    # Serverless / deployment
    migration_database_url: str | None = None
    auto_migrate: bool = False
    serverless: bool = False
    cron_secret: str | None = None
    sandbox_demo: bool = False
    # Where this deployment is reached, for links in notifications.
    public_url: str = LOCAL_URL
    # Email notifications. Off until an SMTP user and password are set.
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    smtp_user: str | None = None
    smtp_password: str | None = field(default=None, repr=False)
    mail_from: str | None = None
    imap_host: str | None = None  # where answers to those emails arrive; without it they are not read
    mail_daily_limit: int = 200

    @property
    def language_models(self) -> tuple[str, ...]:
        """The companies whose model may read messages, the first choice first.
        The next one stands in when the one before it is slow or down."""
        if self.model_mode == "offline-rules":
            return ()
        keys = {"groq": self.groq_api_key, "sarvam": self.sarvam_api_key}
        return tuple(sorted((name for name, key in keys.items() if key), key=lambda name: name != self.llm_provider))

    @property
    def offers_test_shipments(self) -> bool:
        """The company desk may create test shipments in the local simulator, or in
        the TMS sandbox when RELAY_SANDBOX_DEMO allows it. Never in a production TMS."""
        return self.tms_mode == "simulator" or (self.tms_mode == "sandbox" and self.sandbox_demo)

    @property
    def page_pause_minutes(self) -> int:
        """Without a worker the open pages do the waiting work, and each of their
        looks keeps a free database awake. A page nobody has touched for this long,
        enough to see the reminder and the hand-over to the team, asks no more
        until somebody comes back. 0: a page never pauses."""
        return self.reminder_after_minutes + self.escalate_after_minutes + 30 if self.serverless else 0

    @property
    def practice_tms_url(self) -> str:
        """Practice shipments never touch a production TMS."""
        return SANDBOX_TMS_URL if self.tms_mode == "custom" else self.tms_base_url

    @property
    def tms_mode(self) -> str:
        return tms_mode(self.tms_base_url)


class _Numbers:
    """Reads numeric variables, recording a problem (by NAME) instead of raising."""

    def __init__(self, problems: list[str]):
        self.problems = problems

    def _read(self, name: str, default: str, cast, minimum: float):
        raw = os.environ.get(name, "").strip() or default
        try:
            value = cast(raw)
        except ValueError:
            self.problems.append(f"{name} must be a number")
            return cast(default)
        if value < minimum:
            self.problems.append(f"{name} must be at least {minimum}")
            return cast(default)
        return value

    def integer(self, name: str, default: str, minimum: int = 0) -> int:
        return self._read(name, default, int, minimum)

    def decimal(self, name: str, default: str, minimum: float = 0.0) -> float:
        return self._read(name, default, float, minimum)


def public_url() -> str:
    """RELAY_PUBLIC_URL, else the address the hosting platform reports."""
    own = _first_env("RELAY_PUBLIC_URL")
    if own:
        return (own if "://" in own else "https://" + own).rstrip("/")
    names = ("VERCEL_PROJECT_PRODUCTION_URL", "VERCEL_URL")
    host = _first_env(*(names if os.environ.get("VERCEL_ENV") == "production" else ("VERCEL_BRANCH_URL", *names[1:])))
    return "https://" + host if host else LOCAL_URL


def _origins(problems: list[str]) -> tuple[str, ...]:
    """RELAY_APP_ORIGINS: exact addresses, separated by commas. They go into a
    response header, so nothing else is let through."""
    given = [x.strip().rstrip("/") for x in os.environ.get("RELAY_APP_ORIGINS", "").split(",") if x.strip()]
    if not all(re.fullmatch(r"https://[a-z0-9.-]+(:\d+)?|http://(localhost|127\.0\.0\.1)(:\d+)?", x) for x in given):
        problems.append("RELAY_APP_ORIGINS must list addresses such as https://www.example.com, separated by commas")
    return tuple(given)


def _ice_servers(problems: list[str]) -> dict[str, tuple[dict[str, str], ...]]:
    """RELAY_ICE_SERVERS: a JSON list such as [{"urls": "turn:…", "username": "…", "credential": "…"}]."""
    given = os.environ.get("RELAY_ICE_SERVERS", "").strip()
    if not given:
        return {}
    try:
        servers = json.loads(given)
        if isinstance(servers, list) and all(re.match(r"(stun|turn)s?:", str(server["urls"])) for server in servers):
            return {"ice_servers": tuple(servers)}
    except (ValueError, TypeError, KeyError):
        pass
    problems.append('RELAY_ICE_SERVERS must be a JSON list such as [{"urls": "stun:stun.example.com:3478"}]')
    return {}


def _maps_url(problems: list[str]) -> str:
    """RELAY_MAPS_URL: a Nominatim server of your own, "off", or nothing for OpenStreetMap's public one."""
    given = os.environ.get("RELAY_MAPS_URL", "").strip()
    if given.lower() == "off":
        return ""
    if given and not re.match(r"https?://", given):
        problems.append("RELAY_MAPS_URL must be an address such as https://nominatim.example.com/reverse, or off")
    return given or "https://nominatim.openstreetmap.org/reverse"


def load_settings() -> Settings:
    serverless = bool(os.environ.get("VERCEL"))
    problems: list[str] = []
    num = _Numbers(problems)

    raw_db = _first_env("DATABASE_URL", "POSTGRES_URL")
    if raw_db is None and serverless:
        problems.append("DATABASE_URL is not set (connect a Postgres database such as Neon)")
    database_url = normalize_database_url(raw_db or LOCAL_DATABASE_URL)
    raw_migration_db = _first_env("DATABASE_URL_UNPOOLED", "POSTGRES_URL_NON_POOLING")
    migration_url = normalize_database_url(raw_migration_db) if raw_migration_db else database_url

    secret_key = os.environ.get("RELAY_SECRET_KEY", "").strip()
    if not secret_key:
        problems.append("RELAY_SECRET_KEY is not set")

    tms_base_url = _first_env("TMS_BASE_URL") or (SANDBOX_TMS_URL if serverless else LOCAL_TMS_URL)

    stop_ack = os.environ.get("RELAY_STOP_ACK", "silent").strip().lower() or "silent"
    if stop_ack not in STOP_ACK_MODES:
        problems.append(f"RELAY_STOP_ACK must be one of {', '.join(STOP_ACK_MODES)}")

    tms_timeout_s = num.decimal("TMS_TIMEOUT_S", "5", 0.5)
    lease_seconds = num.integer("ACTION_LEASE_SECONDS", "30", 5)
    action_max_attempts = num.integer("ACTION_MAX_ATTEMPTS", "8", 1)
    eval_write_deadline_s = num.decimal("EVAL_WRITE_DEADLINE_S", "45", 0)
    eval_rate_wait_s = num.decimal("EVAL_RATE_WAIT_S", "61", 0)
    tenant_key_ttl_hours = num.integer("TENANT_KEY_TTL_HOURS", "72", 1)
    sarvam_timeout_s = num.decimal("SARVAM_TIMEOUT_S", "8", 0.5)
    reminder_after_minutes = num.integer("RELAY_REMINDER_AFTER_MINUTES", "30", 1)
    escalate_after_minutes = num.integer("RELAY_ESCALATE_AFTER_MINUTES", "60", 1)
    recovery_deadline_s = num.decimal("RELAY_RECOVERY_DEADLINE_S", "8", 0)
    chat_write_deadline_s = num.decimal("RELAY_CHAT_WRITE_DEADLINE_S", "6", 0)
    smtp_port = num.integer("SMTP_PORT", "465", 1)
    mail_daily_limit = num.integer("RELAY_MAIL_DAILY_LIMIT", "200", 0)
    model_daily_limit = num.integer("RELAY_MODEL_DAILY_LIMIT", "500", 0)
    call_daily_limit = num.integer("RELAY_CALL_DAILY_LIMIT", "60", 0)
    smtp_host = _first_env("SMTP_HOST") or "smtp.gmail.com"
    smtp_password = _first_env("SMTP_PASSWORD")
    if smtp_password and smtp_host == "smtp.gmail.com":
        smtp_password = "".join(smtp_password.split())  # Google shows app passwords in groups of four

    app_origins = _origins(problems)
    ice_servers = _ice_servers(problems)

    if problems:
        raise ConfigError(problems)

    return Settings(
        database_url=database_url,
        secret_key=secret_key,
        tms_base_url=tms_base_url,
        enable_eval_endpoints=_bool("ENABLE_EVAL_ENDPOINTS"),
        ops_token=os.environ.get("OPS_TOKEN") or None,
        app_key=_first_env("RELAY_APP_KEY"),
        app_origins=app_origins,
        tms_timeout_s=tms_timeout_s,
        lease_seconds=lease_seconds,
        action_max_attempts=action_max_attempts,
        eval_write_deadline_s=eval_write_deadline_s,
        eval_rate_wait_s=eval_rate_wait_s,
        tenant_key_ttl_hours=tenant_key_ttl_hours,
        model_mode=(_first_env("MODEL_MODE") or "offline-rules").lower(),
        llm_provider=(_first_env("LLM_PROVIDER") or "groq").lower(),
        groq_api_key=_first_env("GROQ_API_KEY"),
        groq_model=_first_env("GROQ_MODEL") or DEFAULT_GROQ_MODEL,
        groq_base_url=_first_env("GROQ_BASE_URL") or "https://api.groq.com/openai/v1",
        sarvam_api_key=_first_env("SARVAM_API_KEY"),
        sarvam_base_url=_first_env("SARVAM_BASE_URL") or "https://api.sarvam.ai",
        sarvam_timeout_s=sarvam_timeout_s,
        call_daily_limit=call_daily_limit,
        **ice_servers,
        maps_url=_maps_url(problems),
        ola_maps_key=_first_env("RELAY_OLA_MAPS_KEY"),
        stop_acknowledgement=stop_ack,
        reminder_after_minutes=reminder_after_minutes,
        escalate_after_minutes=escalate_after_minutes,
        recovery_deadline_s=recovery_deadline_s,
        chat_write_deadline_s=chat_write_deadline_s,
        migration_database_url=migration_url,
        auto_migrate=_bool("RELAY_AUTO_MIGRATE", default=serverless),
        serverless=serverless,
        cron_secret=os.environ.get("CRON_SECRET") or None,
        sandbox_demo=_bool("RELAY_SANDBOX_DEMO", default=tms_mode(tms_base_url) == "sandbox"),
        public_url=public_url(),
        smtp_host=smtp_host,
        smtp_port=smtp_port,
        smtp_user=_first_env("SMTP_USER"),
        smtp_password=smtp_password,
        mail_from=_first_env("SMTP_FROM"),
        imap_host=_first_env("IMAP_HOST") or ("imap.gmail.com" if smtp_host == "smtp.gmail.com" else None),
        mail_daily_limit=mail_daily_limit,
        model_daily_limit=model_daily_limit,
    )
