import re
import unicodedata

# Bump when normalisation changes: content hashes (and therefore duplicate
# detection) depend on it, so existing documents would be seen as changed.
NORMALIZER_VERSION = 1

_LIGATURES = str.maketrans(
    {
        "ﬀ": "ff",
        "ﬁ": "fi",
        "ﬂ": "fl",
        "ﬃ": "ffi",
        "ﬄ": "ffl",
        "ﬅ": "st",
        "ﬆ": "st",
    }
)

# Invisible characters that carry no meaning in extracted prose: soft hyphen,
# zero-width space, word joiner and byte-order mark. Zero-width joiners and
# non-joiners are kept because they are meaningful in some scripts.
_INVISIBLE = {"­", "​", "⁠", "﻿"}

_LINE_BREAKS = re.compile(r"\r\n|[\r  \x0b\x0c\x85]")
_SPACE_RUN = re.compile(r" {2,}")
_BLANK_RUNS = re.compile(r"\n{3,}")


def _replace_characters(text: str) -> str:
    kept: list[str] = []
    for character in text:
        if character == "\n" or character == " ":
            kept.append(character)
        elif character in _INVISIBLE:
            continue
        elif unicodedata.category(character) == "Zs" or character == "\t":
            kept.append(" ")
        elif unicodedata.category(character) == "Cc":
            continue
        else:
            kept.append(character)
    return "".join(kept)


def normalize_text(raw: str) -> str:
    """Normalise extracted page text without changing its meaning.

    Unicode is composed (NFC), Latin ligatures are expanded, line endings are
    unified, other whitespace characters become plain spaces, control
    characters are dropped, runs of spaces collapse, lines are trimmed and
    three or more consecutive newlines become one blank line. Words,
    punctuation, case and hyphenation are left untouched.
    """

    text = unicodedata.normalize("NFC", raw).translate(_LIGATURES)
    text = _LINE_BREAKS.sub("\n", text)
    text = _replace_characters(text)
    lines = [_SPACE_RUN.sub(" ", line).strip() for line in text.split("\n")]
    text = _BLANK_RUNS.sub("\n\n", "\n".join(lines))
    return text.strip("\n")
