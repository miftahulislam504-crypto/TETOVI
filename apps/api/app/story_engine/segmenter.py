"""Cut a cleaned story into beats and find who speaks (update plan v2, 10.1 and 10.2).

This is plain code, not a language model. A beat is one sentence of narration or one spoken line,
with the writer's words exactly as written. Everything that follows (scenes, tags, pictures, voices)
hangs on beats, so the story cannot change on the way.

Two ways of writing are understood:

* **Script mode.** `নাম: সংলাপ` is a spoken line by that name; a line without a name is the narrator;
  text in `[...]` is a director's hint and is not read aloud. It is chosen automatically when several
  lines have names.
* **Prose.** Lines that start with a dash (`— ...`) or hold a quoted passage are speech. The speaker is
  read from the sentence around it ("বন্ধু বলল," / "জিজ্ঞেস করল রহিম।"). That phrase is not read aloud by
  default, because the speech is spoken by its own voice and saying it twice is noise. It is kept as
  `tag_text` so the director still sees it, and it is listed in `dropped`.
"""
import re
from dataclasses import dataclass, field, replace
from typing import List, Optional, Tuple

from app.story_engine.clean import CleanStory
from app.story_engine.hints import Hint, extract_hints
from app.story_engine.textutil import collapse_spaces, nfc, split_sentences

KIND_NARRATION = "narration"
KIND_DIALOGUE = "dialogue"
KIND_QUOTE = "quote"  # reserved: a passage that must be kept word for word (a verse); not produced yet

MODE_SCRIPT = "script"
MODE_PROSE = "prose"

NARRATOR_LABELS = frozenset({
    "নারেটর", "বর্ণনাকারী", "বর্ণনা", "ঘোষক", "ভয়েসওভার", "ভয়েস ওভার", "narrator", "voiceover", "voice over", "voice-over",
})
MAX_SPEECH_CHARS = 600   # a dialogue line in the Story schema may not be longer
_SPEECH_CHUNK = 450

_WORD = r"(?:[\u0980-\u09ff\u200c\u200d]+|[A-Za-z][A-Za-z'’-]*)"
_BN_VERB = (
    r"(?:বলে উঠ(?:ল|লো|লেন)|বল(?:ল|লো|লেন|িল|িলেন)|বলে(?:ছিল|ছিলেন)?|উত্তর দি(?:ল|লো|লেন)|জবাব দি(?:ল|লো|লেন)"
    r"|জিজ্ঞ(?:েস|াসা) কর(?:ল|লো|লেন)|জানতে চাই(?:ল|লো|লেন)|প্রশ্ন কর(?:ল|লো|লেন)|জানা(?:ল|লো|লেন)"
    r"|শুধা(?:ল|লো|লেন)|কহ(?:িল|িলেন)|কই(?:ল|লো)|চেঁচিয়ে উঠ(?:ল|লো|লেন))"
)
_EN_VERB = r"(?:said|asked|replied|answered|whispered|shouted|cried|exclaimed|muttered|added|called|told)"
_VERB = rf"(?:{_BN_VERB}|{_EN_VERB})"
_END = r"[\s,।:;—–\-.!?]*$"
_TAG_AFTER = re.compile(rf"^(?P<pre>(?:{_WORD}\s+){{1,5}}?)(?P<verb>{_VERB}){_END}", re.IGNORECASE)
_TAG_BEFORE = re.compile(rf"^(?P<verb>{_VERB})\s+(?P<post>{_WORD}(?:\s+{_WORD}){{0,2}}){_END}", re.IGNORECASE)

_DASH_LINE = re.compile(r"^\s*(?:[—–―]+|-(?=\s))\s*(?P<body>\S.*)$")
_DASH_SPLIT = re.compile(r"\s*[—–―]+\s*|\s+-\s+")
_LABEL = re.compile(r"^\s*(?P<name>[^\s:：\[\]—–\-\"“”‘’?!।,.][^:：\n\[\]]{0,40}?)\s*[:：]\s*(?P<text>\S.*)$")
_QUOTE = re.compile(r"“([^“”]+)”|\"([^\"]+)\"|«([^«»]+)»|‘([^‘’]+ [^‘’]+)’")
_STARTS_WITH_QUOTE = re.compile(r"^\s*[“\"«‘]")
_LIST_LINE_MAX = 90


@dataclass(frozen=True)
class Beat:
    uid: str
    text: str                       # the writer's words, exactly (after Unicode NFC)
    kind: str                       # narration | dialogue | quote
    paragraph: int                  # index of the paragraph in the cleaned story
    source_start: int               # where this beat sits in the cleaned story text
    source_end: int
    speaker: Optional[str] = None   # the name written before the colon (script mode)
    speaker_tokens: Tuple[str, ...] = ()  # words around the speech verb in prose ("রাফি", "কিছুক্ষণ", ...)
    tag_text: str = ""              # "বন্ধু বলল," : the phrase that named the speaker; not read aloud
    narrator_label: bool = False    # the writer labelled this line as the narrator's
    hints: Tuple[Hint, ...] = ()
    cluster: Optional[int] = None   # beats of one list (the four questions) share a number and stay together

    @property
    def is_speech(self) -> bool:
        return self.kind == KIND_DIALOGUE


@dataclass(frozen=True)
class DroppedText:
    """Words of the story that are not read aloud, and why. Coverage counts them as accounted for."""
    text: str
    reason: str            # "speaker_tag"
    source_start: int
    source_end: int


@dataclass
class Segmented:
    beats: List[Beat]
    mode: str
    speakers: Tuple[str, ...] = ()           # script mode: the names in the order they first speak
    dropped: List[DroppedText] = field(default_factory=list)
    stray_hints: List[Hint] = field(default_factory=list)   # hints at the very end, with nothing after them
    paragraphs: int = 0

    def hint_problems(self) -> List[str]:
        out = []
        for beat in self.beats:
            for hint in beat.hints:
                if not hint.understood:
                    out.append(f"The direction [{hint.raw}] was not understood, so it was not used. "
                               "Known keys: জায়গা, সময়, জিনিস, ভঙ্গি, অভিব্যক্তি, আবেগ, শব্দ.")
        for hint in self.stray_hints:
            out.append(f"The direction [{hint.raw}] is at the end of the story with nothing after it, so it was not used.")
        return out


@dataclass(frozen=True)
class _Tag:
    text: str
    tokens: Tuple[str, ...]


@dataclass
class _Piece:
    """One part of a line, before beats are numbered."""
    kind: str                      # narration | dialogue | tag
    text: str
    tag: Optional[_Tag] = None     # for a dialogue piece: the tag that named its speaker
    speaker: Optional[str] = None
    narrator_label: bool = False
    cluster: Optional[int] = None


def match_tag(text: str) -> Optional[_Tag]:
    """`text` as a speaker tag ("বন্ধু বলল," or "জিজ্ঞেস করল রহিম।"), or None. The whole text must be the tag."""
    candidate = collapse_spaces(text)
    if not candidate or len(candidate) > 80:
        return None
    for pattern, group in ((_TAG_AFTER, "pre"), (_TAG_BEFORE, "post")):
        found = pattern.match(candidate)
        if found:
            words = tuple(w.strip(",।:;.!?—–-") for w in found.group(group).split())
            return _Tag(candidate, tuple(w for w in words if w))
    return None


def _speech_chunks(text: str) -> List[str]:
    if len(text) <= MAX_SPEECH_CHARS:
        return [text]
    chunks, current = [], ""
    for sentence, _, _ in split_sentences(text):
        if current and len(current) + 1 + len(sentence) > _SPEECH_CHUNK:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks


def _trailing_tag(text: str) -> Tuple[str, Optional[_Tag]]:
    """Split `text` into (speech, tag) when its last sentence is a speaker tag and something comes before it."""
    sentences = split_sentences(text)
    if len(sentences) >= 2:
        tag = match_tag(sentences[-1][0])
        if tag:
            return text[: sentences[-1][1]].strip(), tag
    return text, None


def _parse_dash_body(body: str) -> List[_Piece]:
    """The pieces of one dash line: speech, and the tag that goes with it."""
    parts = [p for p in _DASH_SPLIT.split(body) if p.strip()]
    pieces: List[_Piece] = []
    pending_tag: Optional[_Tag] = None
    for part in parts:
        part = part.strip()
        tag = match_tag(part)
        if tag:
            if pieces and pieces[-1].kind == KIND_DIALOGUE and pieces[-1].tag is None:
                pieces[-1].tag = tag
            else:
                pending_tag = tag
            continue
        speech, trailing = _trailing_tag(part)
        pieces.append(_Piece(KIND_DIALOGUE, speech, tag=trailing or pending_tag))
        pending_tag = None
    return pieces


_TERMINATORS = tuple("।?!.…")


def _roles(segment: str, has_next_quote: bool, has_prev_quote: bool) -> Tuple[Optional[_Tag], str, Optional[_Tag]]:
    """The text between two quotes as (trail, middle, lead).

    `trail` is a speaker tag that ends the quote before it ("... বলল সে।"); `lead` is one that leads into
    the quote after it ("বন্ধু বলল,"); `middle` is narration that is neither."""
    sentences = split_sentences(segment)
    if not sentences:
        return None, "", None
    first_text = sentences[0][0]
    first_tag = match_tag(first_text)
    if len(sentences) == 1:
        if not first_tag:
            return None, segment.strip(), None
        ends_sentence = first_text.rstrip().endswith(_TERMINATORS)
        if has_next_quote and (not has_prev_quote or not ends_sentence):
            return None, "", first_tag
        return first_tag, "", None
    trail = first_tag if (first_tag and has_prev_quote) else None
    start = 1 if trail else 0
    end = len(sentences)
    lead = None
    last_tag = match_tag(sentences[-1][0])
    if last_tag and has_next_quote and end - 1 >= start:
        lead, end = last_tag, end - 1
    return trail, " ".join(item[0] for item in sentences[start:end]), lead


def _quote_pieces(line: str) -> Optional[List[_Piece]]:
    """The pieces of a line with quoted speech, or None when no quote in it is speech."""
    spans = list(_QUOTE.finditer(line))
    if not spans:
        return None
    segments, quotes, raws = [], [], []
    cursor = 0
    for span in spans:
        segments.append(line[cursor:span.start()])
        quotes.append(next(g for g in span.groups() if g is not None).strip())
        raws.append(span.group(0))
        cursor = span.end()
    segments.append(line[cursor:])

    for _ in range(2):  # a quoted title in narration is merged back into the text, then the rest is read again
        count = len(quotes)
        roles = [_roles(seg, j < count, j > 0) for j, seg in enumerate(segments)]
        whole_line = count == 1 and not segments[0].strip() and not segments[1].strip()
        tags: List[Optional[_Tag]] = []
        for j in range(count):
            tag = roles[j][2] or roles[j + 1][0]
            if tag is None and quotes[j].rstrip().endswith(",") and j + 1 < count and roles[j + 1][2]:
                tag = roles[j + 1][2]  # "না," বলল মা, "এখন নয়": one speech split by a tag
            tags.append(tag)
        speech = [bool(tag) or whole_line for tag in tags]
        if not any(speech):
            return None
        if all(speech):
            break
        merged_segments, merged_quotes, merged_raws = [segments[0]], [], []
        for j in range(count):
            if speech[j]:
                merged_quotes.append(quotes[j])
                merged_raws.append(raws[j])
                merged_segments.append(segments[j + 1])
            else:
                merged_segments[-1] += raws[j] + segments[j + 1]
        segments, quotes, raws = merged_segments, merged_quotes, merged_raws

    pieces: List[_Piece] = []
    for j in range(len(quotes) + 1):
        if roles[j][1].strip():
            pieces.append(_Piece(KIND_NARRATION, roles[j][1].strip()))
        if j < len(quotes):
            pieces.append(_Piece(KIND_DIALOGUE, quotes[j], tag=tags[j]))
    return pieces


def _looks_like_list(lines: List[str]) -> bool:
    return (len(lines) >= 3 and all(len(l) <= _LIST_LINE_MAX for l in lines)
            and not any(_DASH_LINE.match(l) or _STARTS_WITH_QUOTE.match(l) for l in lines))


def _is_speech_start(text: str) -> bool:
    return bool(_DASH_LINE.match(text) or _STARTS_WITH_QUOTE.match(text))


def detect_mode(lines: List[str]) -> Tuple[str, Tuple[str, ...]]:
    """Script mode when several lines start with a name and a colon. Returns the mode and the names."""
    content = [l for l in lines if l.strip()]
    labels: List[str] = []
    for line in content:
        found = _LABEL.match(line)
        if not found:
            continue
        name = collapse_spaces(found.group("name"))
        if re.search(r"\d", name) or len(name.split()) > 4 or name.endswith(("।", "?", "!")):
            continue
        labels.append(name)
    distinct = {n.casefold() for n in labels}
    if len(labels) >= 3 and len(distinct) >= 2 and len(labels) / max(1, len(content)) >= 0.3:
        speakers: List[str] = []
        for name in labels:
            if name.casefold() not in NARRATOR_LABELS and name not in speakers:
                speakers.append(name)
        return MODE_SCRIPT, tuple(speakers)
    return MODE_PROSE, ()


def segment(story: CleanStory, language: str = "bn", *, drop_speaker_tags: bool = True) -> Segmented:
    """Beats of a cleaned story, in the writer's order. `drop_speaker_tags=False` reads "বন্ধু বলল," aloud as narration."""
    paragraphs = [nfc(p) for p in story.paragraphs]
    offsets, position = [], 0
    for paragraph in paragraphs:
        offsets.append(position)
        position += len(paragraph) + 2

    all_lines = [line for p in paragraphs for line in p.split("\n")]
    visible = [extract_hints(l)[0] for l in all_lines]
    mode, speakers = detect_mode(visible)

    beats: List[Beat] = []
    dropped: List[DroppedText] = []
    pending_hints: List[Hint] = []

    def emit(kind: str, text: str, paragraph: int, start: int, end: int, **extra) -> None:
        text = text.strip()
        if not text:
            return
        hints = tuple(pending_hints)
        pending_hints.clear()
        beats.append(Beat(uid=f"b{len(beats) + 1:03d}", text=text, kind=kind, paragraph=paragraph,
                          source_start=start, source_end=end, hints=hints, **extra))

    def emit_piece(piece: _Piece, paragraph: int, start: int, end: int, carry_tag: Optional[_Tag] = None) -> None:
        if piece.kind == KIND_NARRATION:
            for sentence, s, e in split_sentences(piece.text):
                emit(KIND_NARRATION, sentence, paragraph, start, end, narrator_label=piece.narrator_label,
                     cluster=piece.cluster)
            return
        tag = piece.tag or carry_tag
        tag_text = tag.text if tag else ""
        if tag and not drop_speaker_tags:
            emit(KIND_NARRATION, tag.text, paragraph, start, end)
        elif tag and not (dropped and dropped[-1].text == tag.text and dropped[-1].source_start == start):
            dropped.append(DroppedText(tag.text, "speaker_tag", start, end))
        for chunk in _speech_chunks(piece.text):
            emit(KIND_DIALOGUE, chunk, paragraph, start, end, speaker=piece.speaker,
                 speaker_tokens=tag.tokens if tag else (), tag_text=tag_text if drop_speaker_tags else "")

    for p_index, paragraph in enumerate(paragraphs):
        lines = paragraph.split("\n")
        line_offsets, cursor = [], offsets[p_index]
        for line in lines:
            line_offsets.append(cursor)
            cursor += len(line) + 1
        visible_lines = [t for t in (extract_hints(l)[0] for l in lines) if t]  # a direction line is not a list item
        cluster = p_index if (mode == MODE_PROSE and _looks_like_list(visible_lines)) else None
        carry_tag: Optional[_Tag] = None

        for l_index, raw_line in enumerate(lines):
            start = line_offsets[l_index]
            end = start + len(raw_line)
            text, hints = extract_hints(raw_line)
            pending_hints.extend(hints)
            if not text:
                continue

            if mode == MODE_SCRIPT:
                found = _LABEL.match(text)
                name = collapse_spaces(found.group("name")) if found else ""
                if found and not re.search(r"\d", name) and len(name.split()) <= 4:
                    body = found.group("text").strip()
                    if name.casefold() in NARRATOR_LABELS:
                        emit_piece(_Piece(KIND_NARRATION, body, narrator_label=True), p_index, start, end)
                    else:
                        emit_piece(_Piece(KIND_DIALOGUE, body, speaker=name), p_index, start, end)
                else:
                    emit_piece(_Piece(KIND_NARRATION, text), p_index, start, end)
                continue

            dash = _DASH_LINE.match(text)
            if dash:
                for piece in _parse_dash_body(dash.group("body")):
                    emit_piece(piece, p_index, start, end, carry_tag)
                    carry_tag = None
                continue

            quoted = _quote_pieces(text)
            if quoted:
                for piece in quoted:
                    emit_piece(piece, p_index, start, end, carry_tag)
                    if piece.kind == KIND_DIALOGUE:
                        carry_tag = None
                continue

            # A line whose last sentence is a speaker tag and that leads into speech on the next line:
            # "ঘাটে বসে ছিল মিরা। সে মাঝির দিকে তাকিয়ে বলল," then "— দাদু, ..." The earlier sentences stay narration.
            sentences = split_sentences(text)
            tag = match_tag(sentences[-1][0]) if sentences else None
            next_is_speech = False
            if tag:
                if l_index + 1 < len(lines):
                    next_is_speech = _is_speech_start(extract_hints(lines[l_index + 1])[0])
                elif p_index + 1 < len(paragraphs):
                    next_is_speech = _is_speech_start(extract_hints(paragraphs[p_index + 1].split("\n")[0])[0])
            if tag and next_is_speech:
                lead = text[:sentences[-1][1]].strip()
                if lead:
                    emit_piece(_Piece(KIND_NARRATION, lead, cluster=cluster), p_index, start, end)
                carry_tag = tag
                continue
            emit_piece(_Piece(KIND_NARRATION, text, cluster=cluster), p_index, start, end)

        if carry_tag is not None:  # a tag with no speech after it: it was narration after all
            emit_piece(_Piece(KIND_NARRATION, carry_tag.text), p_index, offsets[p_index], offsets[p_index])

    return Segmented(beats=beats, mode=mode, speakers=speakers, dropped=dropped,
                     stray_hints=list(pending_hints), paragraphs=len(paragraphs))


def spoken_text(segmented: Segmented) -> str:
    """Every beat, in order, as one string: the words that must all appear in the storyboard."""
    return " ".join(b.text for b in segmented.beats)
