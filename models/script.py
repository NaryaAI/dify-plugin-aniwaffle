"""Turns an app's answer into texts the speech API accepts.

Aniwaffle reads `<happy>...</happy>` and `[laughing]` as directions and refuses brackets it does not
know. Answers contain such brackets for other reasons (links, footnotes, HTML), and Dify sends an
answer in pieces, so a tag can also be opened in one piece and closed in the next.
"""

import re

# Characters per request. The first ones are short because each request's audio arrives only when all of
# it is ready. LIMIT is what the Free plan accepts and includes the tags and the backslashes.
SIZES = (80, 160, 320, 400)
LIMIT = 500
# Dify stops a plugin after ten minutes. In our test 626 Japanese characters took 20 seconds.
MAX_TEXT = 10_000
# The API nests three. Open tags are repeated in every request, so there has to be an end.
MAX_OPEN_TAGS = 8

# https://aniwaffle.com/docs/emotion-tags
SPANS = (
    "happy|sad|angry|afraid|disgusted|surprised|embarrassed|aroused|whispering|shouting"
    "|center|(?:left|right):(?:near|far)"
)
SOUNDS = "sighing|gasping|panting|sniffing|laughing|groaning|crying|coughing|licking"
UNIT = re.compile(rf"\\[\[<\\]|</?(?:{SPANS})>|\[(?:{SOUNDS})\]|.", re.DOTALL)

LINK = re.compile(r"(?<!\\)!?\[([^\[\]\n]*)\]\([^()\s]*(?:\([^()\s]*\)[^()\s]*)*(?:\s+\"[^\"\n]*\")?\)")
LINE_BREAK = re.compile(r"(?<!\\)</?(?:br|div|h[1-6]|hr|li|ol|p|pre|ul)(?:\s[^<>]*)?/?>")
# Escaping these like other brackets would be simpler, but in a listening test they were read out as nonsense.
INLINE_HTML = re.compile(r"(?<!\\)</?(?:a|b|code|del|em|i|small|span|strong|sub|sup|u)(?:\s[^<>]*)?/?>")

SENTENCE_END = "。！？!?\n"
AFTER_SENTENCE = "」』）)\"'”’*_"
PAUSE = "、，,;: "


def requests_for(answer: str) -> list[str]:
    """Splits *answer*, at sentence ends where it can, and closes every tag within its request.

    Raises ValueError for more than MAX_TEXT characters.
    """
    text = _without_thinking(answer)
    if len(text) > MAX_TEXT:
        raise ValueError(f"The text has {len(text):,} characters. The limit is {MAX_TEXT:,}. Use a shorter text.")
    text = INLINE_HTML.sub("", LINE_BREAK.sub("\n", LINK.sub(r"\1", text)))
    units = _units(text)
    requests: list[str] = []
    open_tags: list[str] = []
    start = 0
    while start < len(units):
        end = _cut(units, start, SIZES[min(len(requests), len(SIZES) - 1)], sum(map(_cost, open_tags)))
        part = units[start:end]
        spoken = any(not unit.isspace() and not _is_tag(unit) for unit in part)
        opening = "".join(open_tags)
        for unit in filter(_is_tag, part):
            if unit.startswith("</"):
                open_tags.pop()
            else:
                open_tags.append(unit)
        if spoken:
            closing = "".join(f"</{tag[1:]}" for tag in reversed(open_tags))
            requests.append((opening + "".join(part) + closing).strip())
        start = end
    return requests


def _without_thinking(answer: str) -> str:
    """Dify leaves a model's `<think>` blocks in the answer. With Auto Play a piece can hold only one end of a block."""
    text = re.sub(r"<think>.*?(?:</think>|\Z)", "", answer, flags=re.DOTALL)
    return text.rpartition("</think>")[2]


def _units(text: str) -> list[str]:
    """Characters, escapes and tags. Every tag is one that the text opens and closes in order."""
    units: list[str] = []
    open_tags: list[str] = []
    for match in UNIT.finditer(text):
        unit = match[0]
        if unit.startswith("</"):
            if not open_tags or open_tags[-1] != unit[2:]:
                continue  # opened in an earlier piece of the answer
            open_tags.pop()
        elif _is_tag(unit) and len(open_tags) < MAX_OPEN_TAGS:
            open_tags.append(unit[1:])
        elif unit in ("[", "<", "\\") or _is_tag(unit):
            unit = "\\" + unit
        units.append(unit)
    return units


def _is_tag(unit: str) -> bool:
    return len(unit) > 1 and unit[0] == "<"


def _cost(unit: str) -> int:
    """The characters a unit adds to its request. An opening tag also pays for its closing tag."""
    if unit.startswith("</"):
        return 0
    return 2 * len(unit) + 1 if _is_tag(unit) else len(unit)


def _cut(units: list[str], start: int, size: int, carried: int) -> int:
    """Where the request that begins at *start* ends: always after *start*.

    It holds whole sentences up to *size* characters, or else the first sentence. *carried* counts the
    tags that are still open. They and any one unit are far below LIMIT, so at least one unit fits.
    """
    length = sentence = pause = 0
    for i in range(start, len(units)):
        unit = units[i]
        length += _cost(unit)
        if carried + length > LIMIT:
            return sentence or pause or i
        if length > size and sentence:
            return sentence
        following = units[i + 1] if i + 1 < len(units) else " "
        ends = unit in SENTENCE_END or (unit == "." and following.isspace())
        if ends or (sentence == i and sentence and (unit in AFTER_SENTENCE or unit.startswith("</"))):
            sentence = i + 1
        elif unit in PAUSE:
            pause = i + 1
    return len(units)
