"""The closed vocabulary: the only ids the story engine may put on a scene.

The files live in `assets/vocab/` (update plan v2, 11.2). The language model is shown these lists
and may only pick from them; anything it cannot place is `unknown`, never a quiet default. A new
asset is added by adding its id to the file, and the prompts follow.
"""
import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

UNKNOWN = "unknown"
DEFAULT_VOCAB_DIR = Path(__file__).resolve().parents[4] / "assets" / "vocab"

# The kinds the engine reads. Each is `assets/vocab/<kind>.json`.
KINDS = ("locations", "props", "poses", "expressions", "metaphors", "sfx", "weather",
         "music_moods", "hair", "skin", "wardrobe", "accessories")

_SHORT_BENGALI = 4  # a Bengali synonym shorter than this must match a whole word ("চা", not "চাকরি")


class VocabularyError(Exception):
    """A vocabulary file is missing or malformed. The message says which file and what is wrong."""


@dataclass(frozen=True)
class VocabEntry:
    id: str
    label_en: str
    synonyms_en: Tuple[str, ...] = ()
    synonyms_bn: Tuple[str, ...] = ()
    tags: Tuple[str, ...] = ()
    time_of_day_ok: Tuple[str, ...] = ()  # empty means any time


def _key(text: str) -> str:
    text = unicodedata.normalize("NFC", text).casefold().replace("_", " ").replace("-", " ")
    kept = [ch if (unicodedata.category(ch)[0] in "LMN" or ch == " ") else " " for ch in text]
    return re.sub(r"\s+", " ", "".join(kept)).strip()


class Vocabulary:
    def __init__(self, kinds: Dict[str, Tuple[VocabEntry, ...]]):
        self._kinds = kinds
        self._by_id = {kind: {e.id: e for e in entries} for kind, entries in kinds.items()}
        self._phrases: Dict[str, List[Tuple[str, VocabEntry, bool]]] = {}
        for kind, entries in kinds.items():
            phrases = []
            for entry in entries:
                texts = [entry.id, entry.label_en, *entry.synonyms_en, *entry.synonyms_bn]
                for text in texts:
                    key = _key(text)
                    if len(key) >= 2:
                        phrases.append((key, entry, any("\u0980" <= ch <= "\u09ff" for ch in key)))
            self._phrases[kind] = sorted(phrases, key=lambda item: -len(item[0]))

    def kinds(self) -> Tuple[str, ...]:
        return tuple(self._kinds)

    def entries(self, kind: str) -> Tuple[VocabEntry, ...]:
        return self._kinds[kind]

    def ids(self, kind: str) -> Tuple[str, ...]:
        return tuple(e.id for e in self._kinds[kind])

    def has(self, kind: str, value: str) -> bool:
        return value in self._by_id.get(kind, {})

    def get(self, kind: str, value: str) -> Optional[VocabEntry]:
        return self._by_id.get(kind, {}).get(value)

    def label(self, kind: str, value: str, default: str = "") -> str:
        entry = self.get(kind, value)
        return entry.label_en if entry else default

    def match(self, kind: str, text: str, time_of_day: Optional[str] = None) -> Optional[str]:
        """The id that `text` names, or None. `text` may be an id, an English label, or a Bengali or
        English synonym; a longer sentence that contains a synonym also matches (the longest synonym wins)."""
        needle = _key(text)
        if not needle:
            return None
        padded = f" {needle} "
        best: Optional[Tuple[int, int, VocabEntry]] = None
        for phrase, entry, bengali in self._phrases.get(kind, ()):
            if phrase == needle:
                return entry.id
            if bengali and len(phrase) < _SHORT_BENGALI:
                found = f" {phrase} " in padded
            elif bengali:
                found = f" {phrase}" in padded  # a suffix may follow ("লাইব্রেরিতে")
            else:
                found = f" {phrase} " in padded
            if not found:
                continue
            fits = 1 if (not entry.time_of_day_ok or time_of_day in (None, "unspecified")
                         or time_of_day in entry.time_of_day_ok) else 0
            score = (len(phrase), fits)
            if best is None or score > (best[0], best[1]):
                best = (score[0], score[1], entry)
        return best[2].id if best else None


def _read(path: Path, kind: str) -> Tuple[VocabEntry, ...]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise VocabularyError(f"{path} is missing. The story engine needs it to know which {kind} it may use.")
    except (OSError, json.JSONDecodeError) as exc:
        raise VocabularyError(f"{path} could not be read: {exc}")
    entries = raw.get("entries") if isinstance(raw, dict) else None
    if not isinstance(entries, list) or not entries:
        raise VocabularyError(f"{path} must hold a non-empty \"entries\" list.")
    result, seen = [], set()
    for number, item in enumerate(entries, 1):
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not isinstance(item.get("label_en"), str):
            raise VocabularyError(f"{path}, entry {number}: each entry needs a text \"id\" and \"label_en\".")
        if not re.fullmatch(r"[a-z][a-z0-9_]*", item["id"]):
            raise VocabularyError(f"{path}: id '{item['id']}' must be lowercase letters, digits and underscores.")
        if item["id"] in seen or item["id"] == UNKNOWN:
            raise VocabularyError(f"{path}: id '{item['id']}' is repeated or reserved.")
        seen.add(item["id"])
        result.append(VocabEntry(
            id=item["id"], label_en=item["label_en"],
            synonyms_en=tuple(item.get("synonyms_en") or ()), synonyms_bn=tuple(item.get("synonyms_bn") or ()),
            tags=tuple(item.get("tags") or ()), time_of_day_ok=tuple(item.get("time_of_day_ok") or ()),
        ))
    return tuple(result)


@lru_cache(maxsize=4)
def _load(directory: str) -> Vocabulary:
    base = Path(directory)
    return Vocabulary({kind: _read(base / f"{kind}.json", kind) for kind in KINDS})


def load_vocabulary(directory: Optional[Path] = None) -> Vocabulary:
    """The vocabulary in `directory` (default `assets/vocab/`). Cached; restart the API after editing a file."""
    return _load(str(directory or DEFAULT_VOCAB_DIR))
