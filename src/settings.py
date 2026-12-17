"""Paths, environment, and YAML configuration."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv


def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def load_env() -> None:
    load_dotenv(project_root() / ".env", override=False)


def resolve_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = project_root() / path
    return path


def data_dir() -> Path:
    load_env()
    return resolve_path(os.getenv("DATA_DIR", "data"))


def duckdb_path() -> Path:
    load_env()
    return resolve_path(os.getenv("DUCKDB_PATH", "data/processed/adtech.duckdb"))


def llm_settings() -> dict[str, str]:
    load_env()
    return {
        "provider": os.getenv("LLM_PROVIDER", "ollama"),
        "ollama_base_url": os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
        "ollama_model": os.getenv("OLLAMA_MODEL", "your-installed-model"),
    }


@lru_cache(maxsize=1)
def analytics_config() -> dict:
    path = project_root() / "configs" / "analytics.yaml"
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


@lru_cache(maxsize=1)
def agent_config() -> dict:
    path = project_root() / "configs" / "agent.yaml"
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def connect_duckdb(path: Path | None = None, *, read_only: bool = False):
    import duckdb

    db_path = Path(path) if path is not None else duckdb_path()
    if not read_only:
        db_path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(db_path), read_only=read_only)
