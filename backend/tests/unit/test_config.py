"""Deployment settings: Vercel/Neon variable shapes, safe failure messages and
the Fernet key derivation. Values are synthetic."""

from __future__ import annotations

import base64

import httpx
import pytest
from cryptography.fernet import Fernet

from relay.core.config import (
    DEFAULT_GROQ_MODEL,
    LOCAL_TMS_URL,
    SANDBOX_TMS_URL,
    ConfigError,
    load_settings,
    normalize_database_url,
    tms_mode,
)
from relay.core.crypto import Vault, fernet_key
from relay.integrations.tms.client import TmsClient

SECRET = "s3cret-value-that-is-long-enough-for-relay-0001"
VARS = (
    "VERCEL", "DATABASE_URL", "POSTGRES_URL", "DATABASE_URL_UNPOOLED", "POSTGRES_URL_NON_POOLING",
    "RELAY_SECRET_KEY", "TMS_BASE_URL", "RELAY_STOP_ACK", "RELAY_AUTO_MIGRATE", "RELAY_SANDBOX_DEMO",
    "CRON_SECRET", "OPS_TOKEN", "TMS_TIMEOUT_S", "ACTION_MAX_ATTEMPTS", "ENABLE_EVAL_ENDPOINTS",
)


@pytest.fixture
def env(monkeypatch):
    for name in VARS:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("postgres://u:p@host/db?sslmode=require", "postgresql+psycopg://u:p@host/db?sslmode=require"),
        ("postgresql://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("postgresql+psycopg://u@/db?host=/tmp", "postgresql+psycopg://u@/db?host=/tmp"),
    ],
)
def test_database_url_shapes(raw, expected):
    assert normalize_database_url(raw) == expected


def test_vercel_needs_a_database_and_names_variables_only(env):
    env.setenv("VERCEL", "1")
    env.setenv("RELAY_SECRET_KEY", SECRET)
    with pytest.raises(ConfigError) as err:
        load_settings()
    assert any("DATABASE_URL" in p for p in err.value.problems)
    assert SECRET not in str(err.value)


def test_vercel_defaults(env):
    env.setenv("VERCEL", "1")
    env.setenv("RELAY_SECRET_KEY", SECRET)
    env.setenv("DATABASE_URL", "postgres://u:p@pooler.example/db?sslmode=require")
    env.setenv("DATABASE_URL_UNPOOLED", "postgres://u:p@direct.example/db?sslmode=require")
    s = load_settings()
    assert s.serverless and s.auto_migrate
    assert s.database_url.startswith("postgresql+psycopg://u:p@pooler.example/")
    assert s.migration_database_url.startswith("postgresql+psycopg://u:p@direct.example/")
    assert s.tms_base_url == SANDBOX_TMS_URL and s.tms_mode == "sandbox" and s.sandbox_demo
    assert s.stop_acknowledgement == "silent" and not s.enable_eval_endpoints


def test_local_defaults(env):
    env.setenv("RELAY_SECRET_KEY", SECRET)
    s = load_settings()
    assert not s.serverless and not s.auto_migrate
    assert s.tms_base_url == LOCAL_TMS_URL and s.tms_mode == "simulator" and not s.sandbox_demo


def test_invalid_values_are_reported_by_name(env):
    env.setenv("RELAY_SECRET_KEY", SECRET)
    env.setenv("RELAY_STOP_ACK", "loud")
    env.setenv("TMS_TIMEOUT_S", "ten")
    env.setenv("ACTION_MAX_ATTEMPTS", "0")
    with pytest.raises(ConfigError) as err:
        load_settings()
    joined = " ".join(err.value.problems)
    assert "RELAY_STOP_ACK" in joined and "TMS_TIMEOUT_S" in joined and "ACTION_MAX_ATTEMPTS" in joined
    assert "ten" not in joined and "loud" not in joined


def test_missing_secret_key(env):
    with pytest.raises(ConfigError) as err:
        load_settings()
    assert any("RELAY_SECRET_KEY" in p for p in err.value.problems)


def test_tms_modes():
    assert tms_mode("http://127.0.0.1:8100") == "simulator"
    assert tms_mode(SANDBOX_TMS_URL) == "sandbox"
    assert tms_mode("https://tms.example.com") == "custom"


def test_fernet_key_passthrough_and_derivation():
    real = Fernet.generate_key().decode()
    assert fernet_key(real) == real.encode()
    derived = fernet_key(SECRET)
    assert len(base64.urlsafe_b64decode(derived)) == 32 and derived == fernet_key(SECRET)
    vault = Vault(SECRET)
    assert vault.decrypt(vault.encrypt("synthetic")) == "synthetic"


def test_short_secret_is_rejected_without_echo():
    with pytest.raises(ValueError) as err:
        fernet_key("tiny-secret")
    assert "tiny-secret" not in str(err.value)


def test_tms_paths_encode_untrusted_segments():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.raw_path.decode())
        return httpx.Response(200, json={"awb": "x", "timeline": []})

    with TmsClient("http://tms.test", "key", transport=httpx.MockTransport(handler)) as client:
        client.get_shipment("AB/../sandbox?x=1")
        client.check_pincode("11 0042")
    assert seen == ["/v1/shipments/AB%2F..%2Fsandbox%3Fx%3D1", "/v1/pincodes/11%200042"]


def test_the_language_models_follow_the_keys(env):
    for name in ("MODEL_MODE", "GROQ_API_KEY", "GROQ_MODEL", "GROQ_BASE_URL", "LLM_PROVIDER", "SARVAM_API_KEY"):
        env.delenv(name, raising=False)
    env.setenv("RELAY_SECRET_KEY", "x" * 40)
    env.setenv("GROQ_API_KEY", " groq ")
    assert load_settings().language_models == ()  # no network unless it is switched on
    env.setenv("MODEL_MODE", "AI")
    settings = load_settings()
    assert (settings.language_models, settings.groq_api_key, settings.groq_model) == (("groq",), "groq", DEFAULT_GROQ_MODEL)
    assert "groq " not in repr(settings) and "groq_api_key" not in repr(settings)
    env.setenv("SARVAM_API_KEY", "sarvam")
    env.setenv("MODEL_MODE", "sarvam")  # the older name for "ai"
    assert load_settings().language_models == ("groq", "sarvam")
    env.setenv("LLM_PROVIDER", "Sarvam")
    env.setenv("GROQ_MODEL", "openai/gpt-oss-20b")
    assert load_settings().language_models == ("sarvam", "groq") and load_settings().groq_model == "openai/gpt-oss-20b"
    env.setenv("LLM_PROVIDER", "something else")  # never a reason to take the site down
    assert load_settings().language_models == ("groq", "sarvam")
