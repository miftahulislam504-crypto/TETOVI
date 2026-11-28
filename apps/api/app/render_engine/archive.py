"""Zip a folder and unzip one safely. Standard library only: the GitHub runner imports this too.

The render package travels to GitHub as one zip and the finished files come back as another.
Unzipping is where a hostile or damaged archive can do harm (a name like `../../x` writes
outside the folder, a small file that expands to gigabytes fills the disk), so `safe_extract`
refuses both instead of trusting the archive.
"""
import hashlib
import stat
import zipfile
from pathlib import Path, PurePosixPath
from typing import List

from app.render_engine.errors import RenderError

MAX_FILES = 5000
MAX_BYTES = 2 * 1024 ** 3  # GitHub's limit for one release asset


class ArchiveError(RenderError):
    """The archive is unsafe or damaged."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def zip_folder(folder: Path, zip_path: Path) -> str:
    """Zip every file under `folder` (names relative to it) and return the zip's SHA-256."""
    folder, zip_path = Path(folder), Path(zip_path)
    files = sorted(p for p in folder.rglob("*") if p.is_file())
    if not files:
        raise ArchiveError("There is nothing to zip.")
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in files:
            archive.write(path, path.relative_to(folder).as_posix())
    return sha256_file(zip_path)


def _unsafe_name(name: str) -> bool:
    if not name or "\\" in name or name.startswith("/") or ":" in name.split("/")[0]:
        return True
    return any(part in ("..", "") for part in PurePosixPath(name).parts) or PurePosixPath(name).is_absolute()


def safe_extract(zip_path: Path, dest: Path, *, max_files: int = MAX_FILES, max_bytes: int = MAX_BYTES) -> List[str]:
    """Unzip into `dest`. Refuses path tricks, links, too many files and too many bytes."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    names: List[str] = []
    try:
        archive = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ArchiveError(f"The archive cannot be read: {exc}") from exc
    with archive:
        members = [m for m in archive.infolist() if not m.is_dir()]
        if len(members) > max_files:
            raise ArchiveError(f"The archive has {len(members)} files; the limit is {max_files}.")
        if sum(m.file_size for m in members) > max_bytes:
            raise ArchiveError("The archive would expand to more than the allowed size.")
        written = 0
        for member in members:
            if _unsafe_name(member.filename):
                raise ArchiveError(f"The archive contains an unsafe path: {member.filename!r}.")
            if stat.S_ISLNK(member.external_attr >> 16):
                raise ArchiveError(f"The archive contains a link: {member.filename!r}.")
            target = (root / member.filename).resolve()
            if root != target and root not in target.parents:
                raise ArchiveError(f"The archive contains an unsafe path: {member.filename!r}.")
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with archive.open(member) as source, target.open("wb") as out:
                    for block in iter(lambda: source.read(1 << 20), b""):
                        written += len(block)
                        if written > max_bytes:  # the sizes in the header can lie; count what really comes out
                            raise ArchiveError("The archive expanded to more than the allowed size.")
                        out.write(block)
            except (zipfile.BadZipFile, OSError) as exc:
                raise ArchiveError(f"The archive is damaged at {member.filename!r}: {exc}") from exc
            names.append(member.filename)
    return names
