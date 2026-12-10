#!/usr/bin/env python3
"""Download the CC0 music and sound effects listed in assets/sources.json and record their licence (Phase 12.6, 12.7).

    python scripts/fetch_assets.py              # download what is missing, write the manifests
    python scripts/fetch_assets.py --list       # show every file and whether it may be used, and why not
    python scripts/fetch_assets.py --approve calm-pad.mp3   # after listening: allow the track in videos
    python scripts/fetch_assets.py --dry-run    # say what would be done, change nothing

Nothing is trusted on the way in:
  * an entry needs a licence of CC0-1.0 or PUBLIC-DOMAIN, the address of the page that says so, and the day
    that page was read; otherwise it is refused with the reason;
  * the SHA-256 of the downloaded file is written to the manifest, and a later run refuses a file whose bytes
    changed;
  * a new track is `approved: false`. Only --approve (you, after listening) turns it on.

A `sources.json` entry looks like:
  {"file": "calm-pad.mp3", "url": "https://.../calm-pad.mp3", "title": "Calm Pad", "author": "Someone",
   "mood": "calm", "license": "CC0-1.0", "license_url": "https://.../license-page", "license_checked": "2026-12-05",
   "source_url": "https://.../track-page"}
under "music" or "sfx". Downloaded audio files stay out of git (see .gitignore); sources.json and the
manifests are committed, so any machine can fetch the same files again and check them.
"""
import argparse
import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.render_engine.asset_manifest import (  # noqa: E402
    AUDIO_SUFFIXES, MANIFEST_NAME, ManifestError, check_folder, entry_problems, load_entries, sha256_of,
)

KINDS = {"music": "assets/music", "sfx": "assets/sfx"}
MAX_BYTES = 80 * 1024 * 1024
KEEP = ("file", "title", "author", "mood", "tags", "sfx", "license", "license_url", "license_checked", "source_url")


def read_sources(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"{path} could not be read: {exc}")
    if not isinstance(data, dict):
        raise SystemExit(f"{path} must be an object with 'music' and/or 'sfx' lists.")
    return data


def download(url: str, target: Path) -> None:
    if not url.startswith(("https://", "http://", "file://")):
        raise SystemExit(f"Refusing the address {url!r}: only web addresses are downloaded.")
    request = urllib.request.Request(url, headers={"User-Agent": "story-to-video-fetch-assets"})
    temp = target.with_suffix(target.suffix + ".part")
    try:
        with urllib.request.urlopen(request, timeout=60) as response, open(temp, "wb") as out:
            size = 0
            for block in iter(lambda: response.read(1 << 20), b""):
                size += len(block)
                if size > MAX_BYTES:
                    raise SystemExit(f"{url} is larger than {MAX_BYTES // (1024 * 1024)} MB; not downloaded.")
                out.write(block)
    except (urllib.error.URLError, OSError) as exc:
        temp.unlink(missing_ok=True)
        raise RuntimeError(f"could not download {url}: {exc}") from exc
    temp.replace(target)


def duration_of(path: Path) -> Optional[float]:
    if not shutil.which("ffprobe"):
        return None
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, timeout=30).stdout.strip()
        return round(float(out), 2)
    except (ValueError, subprocess.SubprocessError, OSError):
        return None


def fetch_kind(kind: str, entries: List[dict], folder: Path, dry_run: bool) -> int:
    """Returns the number of problems."""
    problems = 0
    folder.mkdir(parents=True, exist_ok=True)
    try:
        manifest = {e["file"]: e for e in load_entries(folder) if isinstance(e, dict) and "file" in e}
    except ManifestError as exc:
        print(f"[{kind}] {exc}")
        return 1
    for entry in entries:
        name = entry.get("file", "?") if isinstance(entry, dict) else "?"
        pre = entry_problems({**(entry if isinstance(entry, dict) else {}), "sha256": "x"})
        if not isinstance(entry.get("url"), str) or not entry["url"]:
            pre.append("'url' is missing")
        if pre:
            print(f"[{kind}] {name}: REFUSED: " + "; ".join(pre))
            problems += 1
            continue
        target = folder / name
        previous = manifest.get(name)
        if dry_run:
            print(f"[{kind}] {name}: would {'check' if target.is_file() else 'download'} from {entry['url']}")
            continue
        if not target.is_file():
            try:
                download(entry["url"], target)
            except RuntimeError as exc:
                print(f"[{kind}] {name}: FAILED: {exc}")
                problems += 1
                continue
            print(f"[{kind}] {name}: downloaded")
        digest = sha256_of(target)
        if previous and previous.get("sha256") and previous["sha256"] != digest:
            print(f"[{kind}] {name}: REFUSED: the file's SHA-256 differs from the one recorded. Delete the file and "
                  "its manifest entry if the change is intended.")
            problems += 1
            continue
        record = {key: entry[key] for key in KEEP if key in entry}
        record["sha256"] = digest
        length = duration_of(target)
        if length is not None:
            record["duration_seconds"] = length
        record["approved"] = bool(previous and previous.get("approved") is True)
        manifest[name] = record
    if not dry_run:
        out = {"tracks": [manifest[k] for k in sorted(manifest)]}
        (folder / MANIFEST_NAME).write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return problems


def list_all(selected: List[str]) -> None:
    for kind in selected:
        folder = ROOT / KINDS[kind]
        usable, blocked = check_folder(folder)
        print(f"{kind} ({KINDS[kind]})")
        for track in usable:
            print(f"  usable   {track.file}  [{track.license}]")
        for name, why in blocked.items():
            print(f"  BLOCKED  {name}: {why}")
        if not usable and not blocked:
            print("  (nothing)")


def approve(name: str, selected: List[str]) -> int:
    for kind in selected:
        folder = ROOT / KINDS[kind]
        try:
            entries = load_entries(folder)
        except ManifestError as exc:
            print(exc)
            return 1
        for entry in entries:
            if isinstance(entry, dict) and entry.get("file") == name:
                if (folder / name).is_file() and sha256_of(folder / name) != entry.get("sha256"):
                    print(f"{name}: the file does not match its record; run fetch_assets.py first.")
                    return 1
                bad = entry_problems(entry)
                if bad:
                    print(f"{name}: cannot be approved: " + "; ".join(bad))
                    return 1
                entry["approved"] = True
                (folder / MANIFEST_NAME).write_text(json.dumps({"tracks": entries}, ensure_ascii=False, indent=2) + "\n",
                                                   encoding="utf-8")
                print(f"{name}: approved ({kind}).")
                return 0
    print(f"{name}: not in any manifest. Add it to assets/sources.json and run fetch_assets.py.")
    return 1


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sources", default=str(ROOT / "assets" / "sources.json"))
    parser.add_argument("--kind", choices=list(KINDS), help="only music or only sfx")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--approve", metavar="FILE")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    selected = [args.kind] if args.kind else list(KINDS)
    if args.list:
        list_all(selected)
        return 0
    if args.approve:
        return approve(args.approve, selected)
    data = read_sources(Path(args.sources))
    problems = 0
    for kind in selected:
        entries = data.get(kind, [])
        if not isinstance(entries, list):
            print(f"'{kind}' in sources.json must be a list.")
            problems += 1
            continue
        problems += fetch_kind(kind, entries, ROOT / KINDS[kind], args.dry_run)
    print("Done." if not problems else f"Done with {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
