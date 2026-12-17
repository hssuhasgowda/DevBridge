import re

# A ticket-style key: 2 to 10 letters, a hyphen and a number (ERSL-1045).
# The pattern is generic; it assumes no project names. Letters and digits
# touching the match on either side disqualify it, so "XERSL-10456A" does not
# yield "ERSL-10456".
_IDENTIFIER = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2,10})-(\d{1,7})(?![A-Za-z0-9])")

# Well-known hyphenated codes that are not tickets (UTF-8, ISO-8601, ...).
_NOT_TICKETS = frozenset(
    {"UTF", "ISO", "SHA", "MD", "TLS", "SSL", "RFC", "IPV", "HTTP", "COVID",
     "WIN", "PDF", "GPT", "PEP"}
)  # fmt: skip


def normalise_identifier(key: str, number: str) -> str:
    """Keys are case-insensitive; the number is kept exactly as written."""

    return f"{key.upper()}-{number}"


def extract_identifiers(text: str) -> list[str]:
    """Normalised, unique ticket identifiers in order of first appearance."""

    found: list[str] = []
    for key, number in _IDENTIFIER.findall(text):
        if key.upper() in _NOT_TICKETS:
            continue
        identifier = normalise_identifier(key, number)
        if identifier not in found:
            found.append(identifier)
    return found
