"""Turns an app's answer into texts the speech API accepts.

Aniwaffle reads `<happy>...</happy>` and `[laughing]` as directions and refuses brackets it does not
know. Answers contain such brackets for other reasons (links, footnotes, HTML), and Dify sends an
answer in pieces, so a tag can also be opened in one piece and closed in the next.
"""

import re

# Characters per request. The first ones are short because each request's audio arrives only when all of
# it is ready; the last value and the tags around it stay below the 500 characters the Free plan accepts.
SIZES = (80, 160, 320, 400)

STANDARD_TAGS = {
    "happy", "sad", "angry", "afraid", "disgusted", "surprised", "embarrassed", "whispering", "shouting",
    "center", "left:near", "left:far", "right:near", "right:far",
    "sighing", "gasping", "sniffing", "laughing", "groaning", "crying", "coughing",
}  # fmt: skip

LINK = re.compile(r"!?\[([^\]\n]*)\]\([^()\s]*(?:\([^()\s]*\)[^()\s]*)*(?:\s+\"[^\"\n]*\")?\)")
HTML = re.compile(r"</?(?:a|b|br|code|del|div|em|i|li|ol|p|pre|small|span|strong|sub|sup|u|ul)(?:\s[^<>]*)?/?>")
UNIT = re.compile(r"\\[\[<\\]|</?([a-z]+(?::[a-z]+)?)>|\[([a-z]+)\]|.", re.DOTALL)
SENTENCE_END = "。！？!?\n"
AFTER_SENTENCE = "」』）)\"'”’*_"
PAUSE = "、，,;: "


def requests_for(text: str, strict: bool = False) -> list[str]:
    """Splits *text* at sentence ends and closes every tag within its request.

    Links keep their words, and HTML markup is dropped. Anything else shaped like a tag is left for the API to judge. With *strict*, only the documented standard
    tags stay tags and everything else is spoken as text.
    """
    units = [_escape(m, strict) for m in UNIT.finditer(HTML.sub("", LINK.sub(r"\1", text)))]
    requests: list[str] = []
    open_tags: list[str] = []
    while units:
        cut = _cut(units, SIZES[min(len(requests), len(SIZES) - 1)])
        part = [f"<{tag}>" for tag in open_tags]
        spoken = False
        for unit in units[:cut]:
            if unit.startswith("</"):
                if not open_tags or open_tags[-1] != unit[2:-1]:
                    continue  # opened in an earlier piece of the answer
                open_tags.pop()
            elif unit.startswith("<"):
                open_tags.append(unit[1:-1])
            else:
                spoken = spoken or not unit.isspace()
            part.append(unit)
        part += [f"</{tag}>" for tag in reversed(open_tags)]
        if spoken:
            requests.append("".join(part).strip())
        units = units[cut:]
    return requests


def _escape(match: re.Match, strict: bool) -> str:
    unit = match[0]
    tag = match[1] or match[2]
    if unit in ("[", "<", "\\") or (tag and strict and tag not in STANDARD_TAGS):
        return "\\" + unit
    return unit


def _cut(units: list[str], size: int) -> int:
    """How many units to send now: whole sentences up to *size* characters, or else the first sentence."""
    length = sentence = pause = 0
    for i, unit in enumerate(units):
        length += len(unit)
        if length > SIZES[-1]:
            return sentence or pause or i
        if length > size and sentence:
            return sentence
        following = units[i + 1] if i + 1 < len(units) else " "
        ends = unit in SENTENCE_END or (unit == "." and following.isspace())
        if ends or (sentence and sentence == i and (unit in AFTER_SENTENCE or unit.startswith("</"))):
            sentence = i + 1
        elif unit in PAUSE:
            pause = i + 1
    return len(units)
