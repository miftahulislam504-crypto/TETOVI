"""Clean a pasted story before it is analyzed, without changing a word of it.

A story pasted from a chat or a notes app carries formatting marks (`### Title`, `**bold**`,
`* ` list bullets). They are not part of the story: spoken aloud they are noise, and a heading
read as narration puts the title in the video twice. Only marks are removed. Wording, the order
of lines, dialogue dashes (`—`) and the paragraph breaks are kept exactly.
"""
import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

# A rough speaking speed in letters (not counting spaces) per second, pauses included. It is an
# estimate to warn about length early; the real length comes from the voice that is used.
SPOKEN_CHARS_PER_SECOND = {"bn": 12.0, "en": 11.0}
DEFAULT_CHARS_PER_SECOND = 11.0

_INVISIBLE = dict.fromkeys(map(ord, "\ufeff\u200b\u2060\u00ad"), None)  # BOM, zero-width space, word joiner, soft hyphen
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s*(.*?)\s*#*\s*$")
_RULE = re.compile(r"^\s*([-*_=])(\s*\1){2,}\s*$")
# `-` is not a bullet here: a dialogue line may start with a hyphen, and it must stay as written.
_BULLET = re.compile(r"^\s{0,6}[*•▪◦‣●]\s+")
_QUOTE_MARK = re.compile(r"^\s{0,3}>+\s?")
_LINK = re.compile(r"\[([^\]\n]+)\]\((?:[^)\s]+)\)")
_BOLD = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_ITALIC = re.compile(r"(?<![\w*])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![\w*])")
_CODE = re.compile(r"`([^`\n]+)`")
_SENTENCE_END = tuple("।?!.…\"”’:;")
# A plain line that follows a heading and is short enough to be a second title (a Bengali title
# under an English one). Longer lines are the story.
_SECOND_TITLE_MAX = 80


@dataclass(frozen=True)
class CleanStory:
    text: str                      # the story without formatting marks; paragraphs are separated by one blank line
    title: Optional[str]           # the heading line at the top, if the story had one
    paragraphs: Tuple[str, ...]    # the paragraphs of `text`
    removed: Tuple[str, ...]       # what was taken out, in plain words, for the person who pasted it


def _strip_inline(line: str) -> str:
    line = _LINK.sub(r"\1", line)
    line = _CODE.sub(r"\1", line)
    for _ in range(2):  # **bold** can wrap *italic* and the other way round
        line = _BOLD.sub(r"\2", line)
        line = _ITALIC.sub(r"\1", line)
    return re.sub(r"[ \t]+", " ", line).strip()


def _heading_text(line: str) -> Optional[str]:
    match = _HEADING.match(line)
    if match is None:
        return None
    return _strip_inline(match.group(1))


def _leading_titles(lines: List[str]) -> Tuple[List[str], int]:
    """The title lines at the top of the story, and how many lines they take."""
    index = 0
    while index < len(lines) and not lines[index].strip():
        index += 1
    titles: List[str] = []
    while index < len(lines):
        heading = _heading_text(lines[index])
        if heading is None:
            break
        if heading:
            titles.append(heading)
        index += 1
    if not titles:
        return [], 0
    # A short plain line directly under the heading, with no sentence ending, is a second title.
    if index < len(lines):
        candidate = _strip_inline(lines[index])
        if candidate and len(candidate) <= _SECOND_TITLE_MAX and not candidate.endswith(_SENTENCE_END) \
                and not candidate.startswith("—"):
            following = lines[index + 1] if index + 1 < len(lines) else ""
            if not following.strip():  # it stands on its own line, then a blank line
                titles.append(candidate)
                index += 1
    return titles, index


def clean_story(raw: str) -> CleanStory:
    """Remove formatting marks from a story. Never changes, merges or reorders the story's own words."""
    removed: List[str] = []
    if any(ord(ch) in _INVISIBLE for ch in raw):
        removed.append("invisible characters")
    text = raw.translate(_INVISIBLE).replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    lines = text.split("\n")

    titles, consumed = _leading_titles(lines)
    if titles:
        removed.append("title line" if len(titles) == 1 else "title lines")
        lines = lines[consumed:]

    cleaned: List[str] = []
    marks = set()
    for line in lines:
        if _RULE.match(line):
            marks.add("divider lines")
            cleaned.append("")
            continue
        heading = _heading_text(line)
        if heading is not None:  # a heading in the middle of the story: its words stay, the marks go
            marks.add("heading marks")
            cleaned.append(heading)
            continue
        stripped = line
        if _QUOTE_MARK.match(stripped):
            stripped = _QUOTE_MARK.sub("", stripped, count=1)
            marks.add("quote marks")
        if _BULLET.match(stripped):
            stripped = _BULLET.sub("", stripped, count=1)
            marks.add("list bullets")
        after = _strip_inline(stripped)
        if after != re.sub(r"[ \t]+", " ", stripped).strip():
            marks.add("bold, italic or link marks")
        cleaned.append(after)
    removed.extend(sorted(marks))

    paragraphs: List[str] = []
    block: List[str] = []
    for line in cleaned + [""]:
        if line:
            block.append(line)
        elif block:
            paragraphs.append("\n".join(block))
            block = []
    return CleanStory(
        text="\n\n".join(paragraphs),
        title=titles[0] if titles else None,
        paragraphs=tuple(paragraphs),
        removed=tuple(removed),
    )


def estimate_spoken_seconds(text: str, language: str) -> float:
    """A rough length of the story read aloud. It counts letters, not spaces or marks."""
    letters = sum(1 for ch in text if not ch.isspace())
    return letters / SPOKEN_CHARS_PER_SECOND.get(language, DEFAULT_CHARS_PER_SECOND)


@dataclass(frozen=True)
class StoryStats:
    paragraphs: int
    characters: int
    estimated_seconds: int
    title: Optional[str]
    removed: Tuple[str, ...]


def story_stats(raw: str, language: str) -> StoryStats:
    story = clean_story(raw)
    return StoryStats(
        paragraphs=len(story.paragraphs),
        characters=sum(1 for ch in story.text if not ch.isspace()),
        estimated_seconds=round(estimate_spoken_seconds(story.text, language)),
        title=story.title,
        removed=story.removed,
    )
