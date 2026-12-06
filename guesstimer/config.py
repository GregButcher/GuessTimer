"""Loading of ``config.json``.

Phase 0: field types, defaults and simple bounds.
Phase 1 adds the cross-field and file-system checks (absolute existing ``pictures_dir``,
``year_min < year_max``).
"""

import json
from pathlib import Path
from typing import Optional, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError

DEFAULT_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"


class ConfigError(Exception):
    """Raised when the configuration file is missing or invalid."""


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    pictures_dir: str
    max_players: int = Field(ge=1)
    round_time_seconds: int = Field(ge=5)
    year_min: int
    year_max: int

    bind_host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    host_key: Optional[str] = Field(default=None, min_length=4)
    year_decay_years: float = Field(default=15, gt=0)
    location_decay_km: float = Field(default=2000, gt=0)
    map_tile_url: str = DEFAULT_TILE_URL


def load_config(path: Union[str, Path]) -> Config:
    """Read and validate a config file, raising ``ConfigError`` with a readable message."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(
            f"Config file not found: {path.resolve()}\n"
            "Copy config.example.json to config.json and adjust it."
        ) from None
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Config file {path} is not valid JSON: {exc}") from None

    try:
        return Config.model_validate(raw)
    except ValidationError as exc:
        lines = [f"Config file {path} is invalid:"]
        for err in exc.errors():
            location = ".".join(str(part) for part in err["loc"]) or "(root)"
            lines.append(f"  - {location}: {err['msg']}")
        raise ConfigError("\n".join(lines)) from None
