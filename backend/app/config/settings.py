"""Environment-driven settings.

Non-secret system behaviour (sensors, actuators, limits) lives in the YAML system
configuration. This module only holds deployment settings and secrets, which are
read from environment variables (prefix ``OOC_``) or the repository ``.env`` file.
"""

from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OOC_",
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = f"sqlite:///{(REPO_ROOT / 'data' / 'organ_on_chip.db').as_posix()}"
    config_path: str = str(REPO_ROOT / "config" / "demo.yaml")
    data_dir: str = str(REPO_ROOT / "data")
    frontend_dist: str = str(REPO_ROOT / "frontend" / "dist")

    # "name:token,name2:token2". Tokens authorise control, configuration and ML writes.
    operator_tokens: str = ""
    # "device_id:token,..." ("*" as device_id allows any configured device).
    device_tokens: str = ""
    # When true, GET endpoints also need an operator token.
    require_auth_for_reads: bool = False

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    log_level: str = "INFO"
    log_json: bool = True

    auto_migrate: bool = True
    background_services: bool = True
    max_clock_skew_s: float = 300.0

    # Dataset upload limits (training module).
    max_upload_mb: int = 1024
    max_extracted_mb: int = 4096
    max_archive_members: int = 200_000

    @property
    def data_path(self) -> Path:
        return Path(self.data_dir)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def operator_token_map(self) -> dict[str, str]:
        """Return {token: operator_name}."""
        return _parse_token_pairs(self.operator_tokens)

    def device_token_map(self) -> dict[str, str]:
        """Return {token: device_id or '*'}."""
        return _parse_token_pairs(self.device_tokens)


def _parse_token_pairs(raw: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in raw.split(","):
        item = item.strip()
        if not item or ":" not in item:
            continue
        name, token = item.split(":", 1)
        name, token = name.strip(), token.strip()
        if name and len(token) >= 8:
            result[token] = name
    return result


def match_token(token: str | None, token_map: dict[str, str]) -> str | None:
    """Constant-time comparison against every configured token."""
    if not token:
        return None
    found: str | None = None
    for candidate, name in token_map.items():
        if secrets.compare_digest(candidate.encode(), token.encode()):
            found = name
    return found


@lru_cache
def get_settings() -> Settings:
    return Settings()
