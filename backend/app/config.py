import ipaddress
import os
from pathlib import Path
from typing import List, Literal
from urllib.parse import urlparse
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_TAILSCALE_CGNAT = ipaddress.ip_network("100.64.0.0/10")


def _is_allowed_local_llm_url(raw_url: str) -> bool:
    parsed = urlparse(raw_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    host = parsed.hostname.lower().strip("[]")
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".ts.net"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or (ip.version == 4 and ip in _TAILSCALE_CGNAT)


class Settings(BaseSettings):
    PROJECT_NAME: str = "FormaX AI Backend"
    API_V1_PREFIX: str = "/api/v1"
    HOST: str = "0.0.0.0"
    PORT: int = 8002

    # Validation constraints matching Member 1 frontend
    MAX_SOURCE_CHARS: int = 50000
    MIN_SOURCE_CHARS: int = 1

    # Provider & Model configuration
    LLM_PROVIDER: Literal["auto", "gemini", "local", "template"] = "auto"
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    DEFAULT_MODEL: str = Field(
        default="gemini-3.1-flash-lite",
        validation_alias="MODEL_NAME",
    )

    # Local LLM configuration (Ollama / llama.cpp / OpenAI-compatible LAN/loopback)
    LOCAL_LLM_RUNTIME: Literal["ollama", "llamacpp", "openai_compat"] = "ollama"
    LOCAL_LLM_BASE_URL: str = ""
    LOCAL_LLM_MODEL: str = "gemma3:4b"
    LOCAL_LLM_NUM_CTX: int = Field(default=4096, ge=512, le=65536)
    LOCAL_LLM_MAX_CONCURRENCY: int = Field(default=1, ge=1, le=8)
    LOCAL_LLM_TIMEOUT_SECONDS: float = Field(default=180.0, ge=5.0, le=600.0)

    # Video generation configuration
    VIDEO_PROVIDER: Literal["auto", "veo", "local"] = "auto"

    # Security thresholds
    PROMPT_INJECTION_BLOCK_THRESHOLD: float = 0.8
    PROMPT_INJECTION_REVIEW_THRESHOLD: float = 0.4

    # Rate Limiting & Denial-of-Wallet settings
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_REQUESTS: int = 30
    RATE_LIMIT_WINDOW_SECONDS: int = 60

    # Data Protection & Sensitive Information settings
    ENABLE_PII_REDACTION: bool = True
    AUDIT_LOG_FILE: str = "logs/security_audit.jsonl"
    DATABASE_PATH: str = Field(
        default=str(Path(__file__).resolve().parents[1] / "data" / "formax.sqlite3"),
        validation_alias="FORMAX_DATABASE_PATH",
    )
    VIDEO_OUTPUT_DIR: str = Field(
        default=str(Path(__file__).resolve().parents[1] / "data" / "videos"),
        validation_alias="FORMAX_VIDEO_DIR",
    )
    OPERATOR_API_TOKEN: str = ""
    REVIEWER_API_TOKEN: str = ""
    ADMIN_API_TOKEN: str = ""

    # CORS
    CORS_ORIGINS: List[str] = ["*"]

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_api_tokens(self):
        tokens = {
            "OPERATOR_API_TOKEN": self.OPERATOR_API_TOKEN,
            "REVIEWER_API_TOKEN": self.REVIEWER_API_TOKEN,
            "ADMIN_API_TOKEN": self.ADMIN_API_TOKEN,
        }
        configured_tokens = [token for token in tokens.values() if token]
        if len(configured_tokens) != len(set(configured_tokens)):
            raise ValueError(
                "OPERATOR_API_TOKEN, REVIEWER_API_TOKEN, and ADMIN_API_TOKEN must be different."
            )
        for name, token in tokens.items():
            if token and len(token) < 32:
                raise ValueError(f"{name} must contain at least 32 characters.")
        if self.LOCAL_LLM_BASE_URL.strip() and not _is_allowed_local_llm_url(
            self.LOCAL_LLM_BASE_URL
        ):
            raise ValueError(
                "LOCAL_LLM_BASE_URL must use http/https and target loopback, RFC1918 LAN, or Tailscale (*.ts.net / 100.64.0.0/10)."
            )
        return self


settings = Settings()
