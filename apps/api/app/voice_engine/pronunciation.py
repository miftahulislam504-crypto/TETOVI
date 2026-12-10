"""The pronunciation dictionary (Phase 12.1): a word or phrase, and how to write it so a Bengali
voice says it the way you want. For example "My Life, My Rules" becomes "মাই লাইফ, মাই রুলস".

It is a plain JSON file the user can edit (models/pronunciation.bn.json):

    {"entries": {"My Life, My Rules": "মাই লাইফ, মাই রুলস"}}

The file is only the spoken form. The text shown in subtitles and the storyboard is never changed.
A missing file is an empty dictionary. A file that cannot be read is an error, not silently ignored,
because the user's own corrections would otherwise vanish without a word.
"""
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

MAX_ENTRIES = 2000
MAX_KEY_CHARS = 80
MAX_VALUE_CHARS = 200

# Seed entries, written only when the file does not exist yet. Each is a well-known name or word
# whose Bengali spelling is not in doubt; the user adds the rest.
SEED_ENTRIES: Dict[str, str] = {
    "My Life, My Rules": "মাই লাইফ, মাই রুলস",
    "OK": "ওকে",
    "Wi-Fi": "ওয়াইফাই",
    "Facebook": "ফেসবুক",
    "YouTube": "ইউটিউব",
    "Google": "গুগল",
}


class PronunciationError(ValueError):
    """The dictionary file or an edit to it is not acceptable."""


def clean_entries(raw) -> Dict[str, str]:
    """Check a mapping of word to spoken form. Keys and values are trimmed; anything wrong is an error."""
    if not isinstance(raw, dict):
        raise PronunciationError("The pronunciation entries must be an object of word: spoken form.")
    if len(raw) > MAX_ENTRIES:
        raise PronunciationError(f"At most {MAX_ENTRIES} entries are allowed.")
    cleaned: Dict[str, str] = {}
    seen_lower: Dict[str, str] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise PronunciationError("Every pronunciation entry must be text to text.")
        key, value = key.strip(), value.strip()
        if not key or not value:
            raise PronunciationError("A pronunciation entry cannot be empty.")
        if len(key) > MAX_KEY_CHARS or len(value) > MAX_VALUE_CHARS:
            raise PronunciationError(f"'{key[:20]}': the word is limited to {MAX_KEY_CHARS} and its spoken form to "
                                     f"{MAX_VALUE_CHARS} characters.")
        # Matching ignores case, so two keys that differ only in case would fight each other.
        folded = key.casefold()
        if folded in seen_lower and seen_lower[folded] != key:
            raise PronunciationError(f"'{key}' and '{seen_lower[folded]}' are the same word in different case; keep one.")
        seen_lower[folded] = key
        cleaned[key] = value
    return cleaned


class Pronunciation:
    """A compiled dictionary. Longer entries win, so "My Life, My Rules" beats "My"."""

    def __init__(self, entries: Optional[Dict[str, str]] = None):
        self.entries: Dict[str, str] = dict(entries or {})
        keys = sorted(self.entries, key=len, reverse=True)
        self._lookup = {key.casefold(): value for key, value in self.entries.items()}
        if keys:
            # A key that starts or ends with a letter must not match inside a longer word.
            parts = []
            for key in keys:
                head = r"(?<![A-Za-z0-9])" if key[0].isalnum() else ""
                tail = r"(?![A-Za-z0-9])" if key[-1].isalnum() else ""
                parts.append(f"{head}{re.escape(key)}{tail}")
            self._pattern: Optional[re.Pattern] = re.compile("|".join(parts), re.IGNORECASE)
        else:
            self._pattern = None

    def apply(self, text: str) -> Tuple[str, List[str]]:
        """The text with every entry replaced, and the entries that were used."""
        used: List[str] = []
        if self._pattern is None:
            return text, used

        def swap(match: "re.Match") -> str:
            used.append(match.group(0))
            return self._lookup[match.group(0).casefold()]

        return self._pattern.sub(swap, text), used

    def fingerprint(self) -> str:
        return json.dumps(self.entries, sort_keys=True, ensure_ascii=False)


def load_entries(path: Optional[Path]) -> Dict[str, str]:
    """The entries of the file. A missing file gives none; an unreadable one raises."""
    if path is None or not Path(path).is_file():
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PronunciationError(f"{path} could not be read: {exc}") from exc
    if not isinstance(data, dict) or "entries" not in data:
        raise PronunciationError(f"{path} must contain an object with an 'entries' object.")
    return clean_entries(data["entries"])


def save_entries(path: Path, entries: Dict[str, str]) -> Dict[str, str]:
    cleaned = clean_entries(entries)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps({"entries": cleaned}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)
    return cleaned


def ensure_seed(path: Optional[Path]) -> None:
    """Write the starter dictionary once, so the user has something to edit."""
    if path is None or Path(path).exists():
        return
    try:
        save_entries(Path(path), SEED_ENTRIES)
    except OSError:
        pass  # a read-only folder: the dictionary just stays empty


class PronunciationStore:
    """The dictionary file with a cache, so planning a project does not read the file again and again.

    The cache is checked against the file's modification time, so an edit made by hand takes effect
    at once. Saving through the API goes through `save`.
    """

    def __init__(self, path: Optional[Path]):
        self.path = Path(path) if path is not None else None
        self._stamp = None
        self._compiled = Pronunciation()

    def _current_stamp(self):
        if self.path is None or not self.path.is_file():
            return None
        info = self.path.stat()
        return (info.st_mtime_ns, info.st_size)

    def compiled(self) -> Pronunciation:
        stamp = self._current_stamp()
        if stamp != self._stamp or (stamp is None and self._compiled.entries):
            self._compiled = Pronunciation(load_entries(self.path))
            self._stamp = stamp
        return self._compiled

    def entries(self) -> Dict[str, str]:
        return dict(self.compiled().entries)

    def save(self, entries: Dict[str, str]) -> Dict[str, str]:
        if self.path is None:
            raise PronunciationError("No pronunciation file is configured.")
        cleaned = save_entries(self.path, entries)
        self._stamp = None
        return cleaned


_STORES: Dict[str, PronunciationStore] = {}


def get_store(path: Optional[Path]) -> PronunciationStore:
    """One store per file for the whole process, so every request sees the same cache."""
    key = str(path) if path is not None else ""
    if key not in _STORES:
        ensure_seed(path)
        _STORES[key] = PronunciationStore(path)
    return _STORES[key]
