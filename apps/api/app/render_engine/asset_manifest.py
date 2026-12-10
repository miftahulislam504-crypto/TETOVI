"""The licence record of music and sound-effect files (Phase 12.6 and 12.7).

A track may be used in a video only if `manifest.json` next to it says, for that exact file:

* its licence is CC0 or public domain, with the address of the page that says so and the day it was read;
* its SHA-256, which must equal the file on disk (a file swapped after the licence was checked is not covered);
* `approved: true`, which the user sets after listening to it.

A file with no such record is not offered and is not rendered; `blocked()` says why, so it is never a silent
omission. `scripts/fetch_assets.py` downloads the files listed in `assets/sources.json` and writes this record.
"""
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

ALLOWED_LICENSES = ("CC0-1.0", "PUBLIC-DOMAIN")
AUDIO_SUFFIXES = (".mp3", ".wav", ".ogg", ".m4a", ".flac")
MANIFEST_NAME = "manifest.json"
MOODS = ("reflective", "tense", "hopeful", "uplifting", "calm", "sad", "dramatic", "playful", "ambient")


class ManifestError(ValueError):
    """The manifest file cannot be read."""


@dataclass(frozen=True)
class Track:
    file: str
    title: str
    author: str
    license: str
    license_url: str
    license_checked: str
    source_url: str
    sha256: str
    approved: bool
    mood: str = ""
    tags: tuple = ()
    duration_seconds: Optional[float] = None
    sfx: str = ""  # sound effects: the id in assets/vocab/sfx.json this file is the sound of (Phase 12.7)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def entry_problems(raw: object) -> List[str]:
    """Why an entry cannot make a file usable; empty when the record is complete. `approved` is not checked here."""
    if not isinstance(raw, dict):
        return ["the entry is not an object"]
    problems = []
    for key in ("file", "title", "license", "license_url", "license_checked", "source_url", "sha256"):
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            problems.append(f"'{key}' is missing")
    name = raw.get("file")
    if isinstance(name, str) and (("/" in name) or ("\\" in name) or name.startswith(".")):
        problems.append("'file' must be a plain file name")
    if isinstance(name, str) and name and Path(name).suffix.lower() not in AUDIO_SUFFIXES:
        problems.append("'file' is not an audio file")
    if isinstance(raw.get("license"), str) and raw["license"] not in ALLOWED_LICENSES:
        problems.append(f"licence '{raw['license']}' is not allowed: only {' or '.join(ALLOWED_LICENSES)}")
    if "sfx" in raw and not isinstance(raw["sfx"], str):
        problems.append("'sfx' must be a vocabulary id")
    url = raw.get("license_url")
    if isinstance(url, str) and url and not url.startswith(("https://", "http://")):
        problems.append("'license_url' must be a web address")
    return problems


def load_entries(folder: Path) -> List[dict]:
    """The raw entries of folder/manifest.json. A missing file means none; an unreadable one is an error."""
    path = Path(folder) / MANIFEST_NAME
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ManifestError(f"{path} could not be read: {exc}") from exc
    tracks = data.get("tracks") if isinstance(data, dict) else None
    if not isinstance(tracks, list):
        raise ManifestError(f"{path} must contain an object with a 'tracks' list.")
    return tracks


_HASH_CACHE: Dict[tuple, str] = {}


def _hash_cached(path: Path) -> str:
    info = path.stat()
    key = (str(path), info.st_mtime_ns, info.st_size)
    if key not in _HASH_CACHE:
        _HASH_CACHE[key] = sha256_of(path)
    return _HASH_CACHE[key]


def check_folder(folder: Path) -> "tuple[List[Track], Dict[str, str]]":
    """(usable tracks, {file name: reason it is not usable}) for every audio file and every entry in the folder."""
    folder = Path(folder)
    blocked: Dict[str, str] = {}
    usable: List[Track] = []
    if not folder.is_dir():
        return usable, blocked
    try:
        entries = load_entries(folder)
    except ManifestError as exc:
        # One unreadable manifest blocks everything, and says so for each file.
        return usable, {p.name: str(exc) for p in sorted(folder.iterdir())
                        if p.is_file() and p.suffix.lower() in AUDIO_SUFFIXES}
    by_file = {e.get("file"): e for e in entries if isinstance(e, dict) and isinstance(e.get("file"), str)}
    for path in sorted(folder.iterdir()):
        if not (path.is_file() and path.suffix.lower() in AUDIO_SUFFIXES):
            continue
        entry = by_file.get(path.name)
        if entry is None:
            blocked[path.name] = "no licence record in manifest.json (only CC0 or public-domain tracks with a record are used)"
            continue
        problems = entry_problems(entry)
        if problems:
            blocked[path.name] = "incomplete licence record: " + "; ".join(problems)
        elif _hash_cached(path) != entry["sha256"]:
            blocked[path.name] = "the file is not the one the licence was recorded for (SHA-256 differs)"
        elif entry.get("approved") is not True:
            blocked[path.name] = "not approved yet: listen to it, then run scripts/fetch_assets.py --approve " + path.name
        else:
            duration = entry.get("duration_seconds")
            usable.append(Track(
                file=path.name, title=entry["title"], author=str(entry.get("author", "")), license=entry["license"],
                license_url=entry["license_url"], license_checked=entry["license_checked"],
                source_url=entry["source_url"], sha256=entry["sha256"], approved=True, mood=str(entry.get("mood", "")),
                tags=tuple(str(t) for t in entry.get("tags", []) if isinstance(t, str)),
                duration_seconds=float(duration) if isinstance(duration, (int, float)) else None,
                sfx=str(entry.get("sfx", "")).strip()))
    for name in by_file:
        if not (folder / name).is_file():
            blocked.setdefault(name, "listed in manifest.json but the file is missing: run scripts/fetch_assets.py")
    return usable, blocked
