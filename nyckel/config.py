"""Config loader: config.yaml (preferences) + environment (secrets)."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def _find(name: str) -> Path:
    """Look in the working directory first (installed package), then the repo root."""
    for base in (Path.cwd(), ROOT):
        if (base / name).exists():
            return base / name
    return Path.cwd() / name


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@lru_cache
def cfg() -> dict:
    _load_dotenv(_find(".env"))
    path = Path(os.environ.get("NYCKEL_CONFIG") or _find("config.yaml"))
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def env(key: str, default: str | None = None) -> str | None:
    cfg()  # ensures .env is loaded
    v = os.environ.get(key)
    return v if v else default


def db_path() -> Path:
    return Path(env("NYCKEL_DB") or str(Path.cwd() / "data" / "nyckel.db"))
