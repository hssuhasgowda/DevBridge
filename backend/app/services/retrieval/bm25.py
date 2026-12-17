"""Deterministic BM25 sparse vectors for Qdrant.

Qdrant ranks sparse vectors by dot product. With the ``idf`` modifier on the
collection, Qdrant multiplies in each term's inverse document frequency from
the collection's own statistics, so only the term-frequency part of BM25 is
computed here:

    weight = tf * (k1 + 1) / (tf + k1 * (1 - b + b * length / average_length))

A query is a set of terms with weight 1. Dot product then equals the BM25
score. Terms map to integer ids with a stable hash, so no vocabulary has to be
stored and the same text always yields the same vector in every process.
"""

import hashlib
import re
from collections import Counter
from dataclasses import dataclass

K1 = 1.2
B = 0.75
# Typical chunk length in terms. The real corpus average is unknown to a
# stateless encoder, so a constant stands in (fastembed's BM25 does the same).
AVERAGE_LENGTH = 200.0

SPARSE_VECTOR_NAME = "bm25"

# Words, plus identifiers and technical terms that contain - _ or . inside
# them (ERSL-1045, snake_case, v2.1, order.service).
_TOKEN = re.compile(r"[a-z0-9]+(?:[-_.][a-z0-9]+)*")
_COMPOUND_SPLIT = re.compile(r"[-_.]")

STOPWORDS = frozenset(
    """
    a an and are as at be been but by for from has have how i if in into
    is it its of on or our that the their them then there these they this
    to was we were what when where which who why will with you your do
    does did can could should would about
    """.split()  # noqa: SIM905
)


@dataclass(frozen=True)
class SparseEncoding:
    """A sparse vector: term ids and weights, sorted by id."""

    indices: tuple[int, ...]
    values: tuple[float, ...]

    def __bool__(self) -> bool:
        return bool(self.indices)


def tokenize(text: str) -> list[str]:
    """Lowercase terms; a compound term also yields its parts.

    ``ersl-1045`` becomes ``ersl-1045``, ``ersl`` and ``1045``, so both the
    whole identifier and its pieces can match. Stop words and one-character
    terms are dropped.
    """

    terms: list[str] = []
    for token in _TOKEN.findall(text.lower()):
        parts = _COMPOUND_SPLIT.split(token)
        candidates = [token, *parts] if len(parts) > 1 else [token]
        for term in candidates:
            if len(term) > 1 and term not in STOPWORDS:
                terms.append(term)
    return terms


def term_id(term: str) -> int:
    """Stable 32-bit id for a term (collisions are negligible at this scale)."""

    digest = hashlib.blake2b(term.encode("utf-8"), digest_size=4).digest()
    return int.from_bytes(digest, "big")


def _build(weights: dict[int, float]) -> SparseEncoding:
    ordered = sorted(weights)
    return SparseEncoding(
        indices=tuple(ordered),
        values=tuple(weights[index] for index in ordered),
    )


def encode_document(text: str) -> SparseEncoding:
    terms = tokenize(text)
    if not terms:
        return SparseEncoding((), ())
    length = len(terms)
    weights: dict[int, float] = {}
    for term, frequency in Counter(terms).items():
        weight = (
            frequency
            * (K1 + 1)
            / (frequency + K1 * (1 - B + B * length / AVERAGE_LENGTH))
        )
        key = term_id(term)
        weights[key] = weights.get(key, 0.0) + weight
    return _build(weights)


def encode_query(text: str) -> SparseEncoding:
    return _build({term_id(term): 1.0 for term in set(tokenize(text))})
