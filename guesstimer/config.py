"""Loading and validation of ``config.json``."""

import json
from pathlib import Path
from typing import Optional, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

DEFAULT_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"


class ConfigError(Exception):
    """Raised when the configuration file is missing or invalid."""


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    pictures_dir: Path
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

    @field_validator("pictures_dir")
    @classmethod
    def _pictures_dir_must_exist(cls, value: Path) -> Path:
        if not value.is_absolute():
            raise ValueError(f"must be an absolute path, got '{value}'")
        if not value.is_dir():
            raise ValueError(f"folder does not exist: '{value}'")
        return value

    @model_validator(mode="after")
    def _year_range_must_be_ordered(self) -> "Config":
        if self.year_min >= self.year_max:
            raise ValueError(
                f"year_min ({self.year_min}) must be smaller than year_max ({self.year_max})"
            )
        return self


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
        raise ConfigError(format_validation_error(f"Config file {path} is invalid:", exc)) from None


def format_validation_error(header: str, exc: ValidationError, prefix: str = "") -> str:
    """Turn a Pydantic error into a readable bullet list."""
    lines = [header] if header else []
    for err in exc.errors():
        location = ".".join(str(part) for part in err["loc"])
        message = err["msg"].removeprefix("Value error, ")
        label = f"{prefix}{location}" if location else prefix.rstrip(": ") or "(root)"
        lines.append(f"  - {label}: {message}")
    return "\n".join(lines)
