"""Loading and validation of the picture folder and its ``pictures.json`` manifest."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from guesstimer.config import format_validation_error

MANIFEST_NAME = "pictures.json"

# Supported picture formats (extension -> HTTP media type).
MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}


class PictureError(Exception):
    """Raised when the picture folder or its manifest is invalid."""


class _ManifestEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: str = Field(min_length=1)
    year: int
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    title: Optional[str] = None
    description: Optional[str] = None


@dataclass(frozen=True)
class Picture:
    index: int
    path: Path
    year: int
    lat: float
    lon: float
    title: Optional[str] = None
    description: Optional[str] = None

    @property
    def media_type(self) -> str:
        return MEDIA_TYPES[self.path.suffix.lower()]


def load_pictures(pictures_dir: Path, year_min: int, year_max: int) -> List[Picture]:
    """Read ``pictures.json`` from ``pictures_dir`` and validate every entry.

    All problems are collected and reported together in one ``PictureError``.
    Pictures are returned in manifest order.
    """
    pictures_dir = Path(pictures_dir)
    manifest_path = pictures_dir / MANIFEST_NAME
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise PictureError(f"Picture manifest not found: {manifest_path}") from None
    except json.JSONDecodeError as exc:
        raise PictureError(f"{manifest_path} is not valid JSON: {exc}") from None

    if not isinstance(raw, list) or not raw:
        raise PictureError(f"{manifest_path} must contain a non-empty JSON list of pictures")

    root = pictures_dir.resolve()
    errors: List[str] = []
    pictures: List[Picture] = []
    seen_files = set()

    for number, item in enumerate(raw, start=1):
        name = item.get("file") if isinstance(item, dict) else None
        label = f"entry #{number}" + (f" ({name})" if name else "")

        try:
            entry = _ManifestEntry.model_validate(item)
        except ValidationError as exc:
            errors.append(format_validation_error("", exc, prefix=f"{label}: "))
            continue

        entry_errors = []
        path = (pictures_dir / entry.file).resolve()
        if path.parent != root:
            entry_errors.append("'file' must be a plain file name inside the picture folder")
        elif not path.is_file():
            entry_errors.append(f"file not found: {path}")
        if path.suffix.lower() not in MEDIA_TYPES:
            supported = ", ".join(sorted(MEDIA_TYPES))
            entry_errors.append(f"unsupported file type '{path.suffix}' (supported: {supported})")
        if entry.file.lower() in seen_files:
            entry_errors.append("file is listed more than once")
        if not year_min <= entry.year <= year_max:
            entry_errors.append(
                f"year {entry.year} is outside the slider range {year_min}-{year_max}"
            )

        seen_files.add(entry.file.lower())
        if entry_errors:
            errors.extend(f"  - {label}: {message}" for message in entry_errors)
            continue

        pictures.append(
            Picture(
                index=len(pictures),
                path=path,
                year=entry.year,
                lat=entry.lat,
                lon=entry.lon,
                title=entry.title,
                description=entry.description,
            )
        )

    if errors:
        raise PictureError("\n".join([f"{manifest_path} has problems:", *errors]))
    return pictures
