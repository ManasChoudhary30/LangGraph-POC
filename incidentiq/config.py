"""Runtime configuration.

Settings come from `config.yaml` (non-secret) with two override layers:
  1. `config.yaml`  — the canonical settings file (edit this).
  2. environment / `.env` — an env var of the same UPPER_SNAKE name overrides
     the YAML value; API KEYS live here only (never in YAML).

So: settings live in YAML, secrets live in .env, and env vars can override
either for a one-off run. If no provider key is available, the app falls back to
MOCK mode so the whole graph still runs offline.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

# Load .env into the process environment (API keys, plus any overrides).
load_dotenv()

_ROOT = Path(__file__).resolve().parent.parent          # repo root (langgraph/)
_CONFIG_PATH = Path(os.getenv("INCIDENTIQ_CONFIG", str(_ROOT / "config.yaml")))


def _load_yaml() -> dict[str, Any]:
    if _CONFIG_PATH.exists():
        with open(_CONFIG_PATH, encoding="utf-8") as fh:
            return yaml.safe_load(fh) or {}
    return {}


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on")


class Settings:
    """Loaded once from config.yaml, with env-var overrides."""

    def __init__(self) -> None:
        cfg = _load_yaml()
        models = cfg.get("models", {})
        run = cfg.get("run", {})
        retr = cfg.get("retriever", {})
        vdb = retr.get("vector_db", {})

        # --- provider + model routing (env overrides YAML) ------------------
        self.llm_provider = os.getenv("LLM_PROVIDER", cfg.get("llm_provider", "google_genai"))
        self.cheap_model = os.getenv("CHEAP_MODEL", models.get("cheap", "gemini-3.5-flash-lite"))
        self.mid_model = os.getenv("MID_MODEL", models.get("mid", "gemini-3.5-flash-lite"))
        self.strong_model = os.getenv("STRONG_MODEL", models.get("strong", "gemini-3.5-flash-lite"))

        # --- run controls ---------------------------------------------------
        self.force_mock = _as_bool(os.getenv("FORCE_MOCK", run.get("force_mock", False)))
        self.max_iterations = int(os.getenv("MAX_ITERATIONS", run.get("max_iterations", 4)))

        # --- retriever (RAG source) ----------------------------------------
        self.retriever_mode = os.getenv("RETRIEVER_MODE", retr.get("mode", "canned"))
        self.retriever_top_k = int(os.getenv("RETRIEVER_TOP_K", retr.get("top_k", 3)))
        self.vector_db_url = os.getenv("VECTOR_DB_URL", vdb.get("url", "http://localhost:8001"))
        self.vector_db_namespace = os.getenv(
            "VECTOR_DB_NAMESPACE", vdb.get("namespace", "historical_incidents"))

        # --- API keys (SECRETS: environment/.env only, never YAML) ---------
        self.google_api_key = os.getenv("GOOGLE_API_KEY")
        self.anthropic_api_key = os.getenv("ANTHROPIC_API_KEY")
        self.openai_api_key = os.getenv("OPENAI_API_KEY")
        self.groq_api_key = os.getenv("GROQ_API_KEY")

    # ---- derived helpers ---------------------------------------------------
    @property
    def tier_models(self) -> dict[str, str]:
        return {"cheap": self.cheap_model, "mid": self.mid_model, "strong": self.strong_model}

    @property
    def _provider_key(self) -> str | None:
        return {
            "google_genai": self.google_api_key,
            "anthropic": self.anthropic_api_key,
            "openai": self.openai_api_key,
            "groq": self.groq_api_key,
        }.get(self.llm_provider)

    @property
    def mock_mode(self) -> bool:
        """Run the scripted offline brain when forced or no key is available."""
        return self.force_mock or not self._provider_key

    def export_key_to_env(self) -> None:
        """Surface the configured key to the environment the LLM SDKs read."""
        env_name = {
            "google_genai": "GOOGLE_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
            "openai": "OPENAI_API_KEY",
            "groq": "GROQ_API_KEY",
        }.get(self.llm_provider)
        if env_name and self._provider_key:
            os.environ[env_name] = self._provider_key


settings = Settings()
