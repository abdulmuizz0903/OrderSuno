"""Paths and settings. Every value can be overridden by an environment variable.

Keys are read from the environment, then from `.env` files (this folder's,
then the repo root's) without overriding anything already set. A value that
still starts with "your-" (the .env.example placeholder) counts as unset.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = PIPELINE_DIR.parent.parent
DATA_DIR = PIPELINE_DIR / "data"


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip().removeprefix("export ").strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv(PIPELINE_DIR / ".env")
_load_dotenv(REPO_DIR / ".env")


def env(name: str, default: str = "") -> str:
    value = os.environ.get(name, default).strip()
    return "" if value.lower().startswith("your-") else value


def env_float(name: str, default: float) -> float:
    try:
        return float(env(name) or default)
    except ValueError:
        return default


def env_int(name: str, default: int) -> int:
    return int(env_float(name, default))


@dataclass
class Paths:
    out: Path = field(default_factory=lambda: Path(env("PIPELINE_OUT") or PIPELINE_DIR / "out"))
    menus: Path = field(default_factory=lambda: Path(env("MENUS_PATH") or DATA_DIR / "menus.json"))
    asr_examples: Path = field(default_factory=lambda: Path(env("ASR_EXAMPLES_PATH")
                                                            or DATA_DIR / "asr_style_examples.json"))

    @property
    def quota(self) -> Path:
        return self.out / "quota.json"

    def stage(self, name: str) -> Path:
        path = self.out / name
        path.mkdir(parents=True, exist_ok=True)
        return path


paths = Paths()
