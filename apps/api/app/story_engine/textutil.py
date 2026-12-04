"""Small text helpers the story engine shares: sentences, scripts and a comparison key.

Nothing here rewrites the writer's words. `compare_key` is only for comparing two texts; the
text that goes into a storyboard is always the writer's own (after Unicode NFC, which does not
change how it looks).
"""
import re
import unicodedata
from typing import List, Tuple

BENGALI_RANGE = "\u0980-\u09ff"
_BENGALI_LETTER = re.compile(f"[{BENGALI_RANGE}]")
_BENGALI_WORD_CHAR = re.compile(f"[{BENGALI_RANGE}\u200c\u200d]")
_LATIN_LETTER = re.compile(r"[A-Za-z]")
# A "word" for the checks below: a run of letters, marks, digits and joiners. Punctuation ends it.
_TOKEN = re.compile(rf"[\w{BENGALI_RANGE}\u200c\u200d]+", re.UNICODE)

SENTENCE_END = "।?!…‼⁇⁈"
_CLOSERS = "\"'”’)»]"
_ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "prof", "st", "vs", "etc", "no", "sr", "jr", "md"}
_INVISIBLE = dict.fromkeys(map(ord, "\ufeff\u200b\u2060\u00ad"), None)


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def has_bengali(text: str) -> bool:
    return _BENGALI_LETTER.search(text) is not None


def is_bengali_char(ch: str) -> bool:
    return _BENGALI_LETTER.match(ch) is not None


def tokens(text: str) -> List[str]:
    return _TOKEN.findall(text)


def mixed_script_tokens(text: str) -> List[str]:
    """Words that mix Bengali and Latin letters ("নিwebtokenমম"): the signature of a small model that is
    breaking words. A word the writer wrote that way is not broken, so callers compare with the story."""
    found = []
    for token in tokens(text):
        if _BENGALI_LETTER.search(token) and _LATIN_LETTER.search(token):
            found.append(token)
    return found


def compare_key(text: str) -> str:
    """The text with spaces, punctuation and invisible characters removed and case folded, to compare
    two texts that differ only in spacing or punctuation."""
    text = nfc(text).translate(_INVISIBLE).casefold()
    kept = []
    for ch in text:
        category = unicodedata.category(ch)
        if category[0] in "LMN":  # letters, combining marks (Bengali vowel signs), numbers
            kept.append(ch)
    return "".join(kept)


def _is_sentence_dot(text: str, index: int) -> bool:
    before = text[index - 1] if index > 0 else ""
    after = text[index + 1] if index + 1 < len(text) else ""
    if before.isdigit() and after.isdigit():
        return False  # 3.5
    start = index
    while start > 0 and (text[start - 1].isalpha() or text[start - 1] == "."):
        start -= 1
    word = text[start:index].lower().strip(".")
    if word in _ABBREVIATIONS:
        return False
    if len(word) == 1 and word.isalpha() and word.isupper() is False and text[start:index].isupper():
        return False
    if len(text[start:index]) == 1 and text[start:index].isupper():
        return False  # an initial: "A. Rahman"
    return True


def split_sentences(text: str) -> List[Tuple[str, int, int]]:
    """Sentences with their (start, end) offsets in `text`. A sentence keeps its ending mark and any
    closing quote after it. Quotes are not understood here: split a quoted passage before calling."""
    result: List[Tuple[str, int, int]] = []
    start = 0
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in SENTENCE_END or ch == ".":
            if ch == "." and not _is_sentence_dot(text, i):
                i += 1
                continue
            j = i + 1
            while j < n and (text[j] in SENTENCE_END or text[j] == "."):
                j += 1
            while j < n and text[j] in _CLOSERS:
                j += 1
            if j >= n or text[j].isspace():
                _push(result, text, start, j)
                start = j
            i = j
            continue
        i += 1
    _push(result, text, start, n)
    return result


def _push(result: list, text: str, start: int, end: int) -> None:
    piece = text[start:end]
    stripped = piece.strip()
    if not stripped:
        return
    lead = len(piece) - len(piece.lstrip())
    result.append((stripped, start + lead, start + lead + len(stripped)))


def collapse_spaces(text: str) -> str:
    return re.sub(r"[ \t]+", " ", text).strip()


def repeated_phrase(text: str, n: int = 3, min_repeats: int = 3):
    """A run of `n` words that appears `min_repeats` times or more in `text`, or None. A small model that
    loops ("তার মানুষগুলোর প্রতি ভাবে ...") leaves exactly this. Callers decide whether the story itself has such a refrain."""
    from collections import Counter

    words = [w.casefold() for w in tokens(text)]
    if len(words) < n * min_repeats:
        return None
    counts = Counter(tuple(words[i:i + n]) for i in range(len(words) - n + 1))
    gram, count = counts.most_common(1)[0]
    return " ".join(gram) if count >= min_repeats else None
