import json
from pathlib import Path

import pytest

from guesstimer.pictures import PictureError, load_pictures

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples" / "pictures"


def entry(file="a.jpg", year=1990, lat=10.0, lon=20.0, **extra):
    return dict(file=file, year=year, lat=lat, lon=lon, **extra)


def write_manifest(folder, entries, create_files=True):
    if create_files:
        for item in entries:
            if isinstance(item, dict) and "file" in item:
                target = folder / item["file"]
                if target.parent == folder:
                    target.write_bytes(b"fake image")
    (folder / "pictures.json").write_text(json.dumps(entries), encoding="utf-8")


def load(folder):
    return load_pictures(folder, 1900, 2025)


def test_valid_manifest_keeps_order(pictures_dir):
    write_manifest(pictures_dir, [
        entry("b.png", title="B", description="second"),
        entry("a.JPG"),
        entry("c.jpeg"),
    ])
    pictures = load(pictures_dir)
    assert [p.path.name for p in pictures] == ["b.png", "a.JPG", "c.jpeg"]
    assert [p.index for p in pictures] == [0, 1, 2]
    assert pictures[0].title == "B" and pictures[0].description == "second"
    assert pictures[1].title is None
    assert [p.media_type for p in pictures] == ["image/png", "image/jpeg", "image/jpeg"]


def test_sample_set_is_valid():
    assert len(load(SAMPLES_DIR)) == 4


def test_missing_manifest(pictures_dir):
    with pytest.raises(PictureError, match="manifest not found"):
        load(pictures_dir)


def test_broken_manifest_json(pictures_dir):
    (pictures_dir / "pictures.json").write_text("[", encoding="utf-8")
    with pytest.raises(PictureError, match="not valid JSON"):
        load(pictures_dir)


@pytest.mark.parametrize("content", [[], {}, "x"])
def test_manifest_must_be_non_empty_list(pictures_dir, content):
    (pictures_dir / "pictures.json").write_text(json.dumps(content), encoding="utf-8")
    with pytest.raises(PictureError, match="non-empty JSON list"):
        load(pictures_dir)


def test_missing_image_file(pictures_dir):
    write_manifest(pictures_dir, [entry("gone.jpg")], create_files=False)
    with pytest.raises(PictureError, match="file not found"):
        load(pictures_dir)


@pytest.mark.parametrize("name", ["doc.txt", "photo.webp", "anim.gif", "scan.bmp"])
def test_unsupported_extension(pictures_dir, name):
    write_manifest(pictures_dir, [entry(name)])
    with pytest.raises(PictureError, match=r"unsupported file type .*\(supported: \.jpeg, \.jpg, \.png\)"):
        load(pictures_dir)


@pytest.mark.parametrize("name", ["../outside.jpg", "sub/inner.jpg"])
def test_file_must_be_inside_folder(pictures_dir, name):
    write_manifest(pictures_dir, [entry(name)])
    with pytest.raises(PictureError, match="plain file name"):
        load(pictures_dir)


def test_duplicate_file(pictures_dir):
    write_manifest(pictures_dir, [entry("a.jpg"), entry("A.jpg")])
    with pytest.raises(PictureError, match="more than once"):
        load(pictures_dir)


@pytest.mark.parametrize("year", [1899, 2026])
def test_year_outside_slider_range(pictures_dir, year):
    write_manifest(pictures_dir, [entry(year=year)])
    with pytest.raises(PictureError, match="outside the slider range"):
        load(pictures_dir)


@pytest.mark.parametrize("field, value", [("lat", 90.5), ("lat", -91), ("lon", 180.1), ("lon", -181)])
def test_coordinates_out_of_range(pictures_dir, field, value):
    write_manifest(pictures_dir, [entry(**{field: value})])
    with pytest.raises(PictureError, match=field):
        load(pictures_dir)


def test_missing_and_unknown_fields(pictures_dir):
    write_manifest(pictures_dir, [{"file": "a.jpg", "lat": 1, "lon": 2, "colour": "red"}])
    with pytest.raises(PictureError) as info:
        load(pictures_dir)
    assert "year" in str(info.value)
    assert "colour" in str(info.value)


def test_all_problems_reported_with_entry_labels(pictures_dir):
    write_manifest(pictures_dir, [entry("ok.jpg"), entry("bad.jpg", year=1800), entry("x.bmp")])
    with pytest.raises(PictureError) as info:
        load(pictures_dir)
    message = str(info.value)
    assert "entry #2 (bad.jpg)" in message
    assert "entry #3 (x.bmp)" in message
    assert "entry #1" not in message
