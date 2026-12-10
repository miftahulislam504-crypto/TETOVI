"""Text normalization and chunking for TTS.

Unicode composition is left untouched on purpose: Bengali has letters (such as the nukta
forms) that normalize differently under NFC and NFD, and each voice model expects the form
it was trained on. Zero-width joiner and non-joiner are kept because they change how
Bengali conjuncts are shaped.
"""
import re
import unicodedata
from typing import List

TERMINAL = "।.!?"
_KEEP_INVISIBLE = {"\u200c", "\u200d"}
_QUOTES_TO_DROP = "\u201c\u201d\u201e\u00ab\u00bb\""
_ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "prof", "st", "sr", "jr", "vs", "etc", "no"}
_BOUNDARY = re.compile(r"(?<=[।!?])\s+|(?<=\.)\s+")
_CLAUSE_BOUNDARY = re.compile(r"(?<=[,;:\u060c])\s+")


def normalize_text(text: str, language: str) -> str:
    """Clean text for speech. Returns '' when nothing speakable is left."""
    cleaned = []
    for ch in text:
        if ch in _KEEP_INVISIBLE:
            cleaned.append(ch)
        elif unicodedata.category(ch) in ("Cc", "Cf"):
            cleaned.append(" " if ch.isspace() else "")
        else:
            cleaned.append(ch)
    text = "".join(cleaned)
    for ch in _QUOTES_TO_DROP:
        text = text.replace(ch, "")
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    # Markdown left in a line by hand-editing or pasting: a voice would read the marks aloud or stumble on them.
    text = re.sub(r"(?m)^\s*#{1,6}\s+", "", text)
    text = text.replace("*", "").replace("`", "")
    text = re.sub(r"(?<!\w)_+|_+(?!\w)", "", text)
    text = text.replace("\u2026", "...")
    text = re.sub(r"\s*[\u2014\u2013]\s*", ", ", text)
    text = re.sub(r"\.{4,}", "...", text)
    text = re.sub(r"([!?।])\1+", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,;:!?।.])", r"\1", text)
    text = re.sub(r",\s*([.!?।])", r"\1", text)
    if not any(ch.isalnum() for ch in text):
        return ""
    if text[-1] not in TERMINAL:
        text += "।" if language == "bn" else "."
    return text


def _ends_with_abbreviation(piece: str) -> bool:
    token = piece.split()[-1] if piece.split() else ""
    if not token.endswith(".") or token.endswith(".."):
        return False
    stem = token[:-1]
    if stem.lower() in _ABBREVIATIONS:
        return True
    return len(stem) == 1 and stem.isalpha() and stem.isupper()


def split_sentences(text: str) -> List[str]:
    """Split at sentence ends, without cutting after common abbreviations such as 'Mr.'"""
    merged: List[str] = []
    for piece in _BOUNDARY.split(text):
        if merged and _ends_with_abbreviation(merged[-1]):
            merged[-1] += " " + piece
        else:
            merged.append(piece)
    return [piece.strip() for piece in merged if piece.strip()]


def _split_words(text: str, max_chars: int) -> List[str]:
    pieces, current = [], ""
    for word in text.split():
        while len(word) > max_chars:  # one word longer than the limit: cut it
            if current:
                pieces.append(current)
                current = ""
            pieces.append(word[:max_chars])
            word = word[max_chars:]
        candidate = f"{current} {word}".strip()
        if len(candidate) <= max_chars:
            current = candidate
        else:
            pieces.append(current)
            current = word
    if current:
        pieces.append(current)
    return pieces


def _split_long(sentence: str, max_chars: int) -> List[str]:
    if len(sentence) <= max_chars:
        return [sentence]
    pieces, current = [], ""
    for clause in _CLAUSE_BOUNDARY.split(sentence):
        candidate = f"{current} {clause}".strip()
        if len(candidate) <= max_chars:
            current = candidate
            continue
        if current:
            pieces.append(current)
        if len(clause) <= max_chars:
            current = clause
        else:
            *whole, current = _split_words(clause, max_chars)
            pieces.extend(whole)
    if current:
        pieces.append(current)
    return pieces


def chunk_text(text: str, max_chars: int) -> List[str]:
    """Split normalized text into pieces of at most `max_chars`, at sentence ends first,
    then at commas and similar marks, and only then at spaces."""
    chunks: List[str] = []
    for sentence in split_sentences(text):
        chunks.extend(_split_long(sentence, max_chars))
    return chunks


# Phase 12.5 (pacing): how much longer the voice waits after a sentence that ends a certain way.
PACING_EXTRA = {"?": 0.10, "...": 0.25}  # seconds on top of the voice's normal sentence gap; first estimates


def gap_extra(chunk: str) -> float:
    """Extra silence after `chunk`: a little after a question, more after an ellipsis."""
    stripped = chunk.rstrip()
    if stripped.endswith("..."):
        return PACING_EXTRA["..."]
    if stripped.endswith("?"):
        return PACING_EXTRA["?"]
    return 0.0


PACING_VERSION = 1


def pacing_marker(text: str) -> str:
    """'' unless a sentence that is not the last one ends in '?' or '...', in which case the audio has extra
    pauses and an old recording of the same text is out of date. Kept out of the hash when empty, so the
    hash of every other line is unchanged."""
    sentences = split_sentences(text)
    return f"p{PACING_VERSION}" if any(gap_extra(sentence) > 0 for sentence in sentences[:-1]) else ""
