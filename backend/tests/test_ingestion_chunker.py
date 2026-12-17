import math

import pytest

from backend.app.core.ingestion_config import (
    ChunkingConfig,
    EmbeddingModelConfig,
    UploadLimits,
)
from backend.app.services.ingestion.chunker import Chunker
from backend.app.services.ingestion.hashing import chunk_identity, sha256_text
from backend.app.services.ingestion.structure import Block
from backend.tests.ingestion_fakes import (
    MODEL,
    SMALL_CHUNKING,
    WordCounter,
    make_chunker,
    sentence,
)


class CharCounter:
    """Four characters per token, so unbroken strings need character splits."""

    special_token_count = 2

    def count(self, text: str) -> int:
        return math.ceil(len(text) / 4)


def section(heading, *paragraphs, page=1):
    blocks = [Block("heading", heading, page)] if heading else []
    blocks.extend(Block("paragraph", text, page) for text in paragraphs)
    return blocks


def document(*sections):
    return [block for blocks in sections for block in blocks]


def hashes(chunks):
    return [chunk.content_hash for chunk in chunks]


def words(prefix, count):
    return " ".join(f"{prefix}{index}" for index in range(count))


# Structure and limits -------------------------------------------------


def test_no_blocks_give_no_chunks():
    assert make_chunker().chunk([]) == []


def test_every_chunk_respects_the_token_limit_and_metadata_is_consistent():
    blocks = document(
        *[
            section(
                f"Section {index} title",
                *[sentence(f"s{index}p{n}", 30) for n in range(4)],
                page=index + 1,
            )
            for index in range(5)
        ]
    )

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) > 5
    counter = WordCounter()
    for position, chunk in enumerate(chunks):
        assert chunk.chunk_index == position
        assert chunk.token_count == counter.count(chunk.text)
        assert 1 <= chunk.token_count <= SMALL_CHUNKING.max_tokens
        assert chunk.content_hash == sha256_text(chunk.text)
        assert chunk.page_start <= chunk.page_end


def test_related_paragraphs_stay_together_in_one_chunk():
    blocks = section(
        "Short section",
        words("a", 10),
        words("b", 10),
        words("c", 10),
    )

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) == 1
    assert "\n\n".join([words("a", 10), words("b", 10), words("c", 10)]) in (
        chunks[0].text
    )


def test_paragraphs_are_not_split_into_one_chunk_each():
    blocks = section("Title", *[words(f"p{n}x", 12) for n in range(6)])

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) < 6


def test_chunks_begin_with_their_heading_and_record_it():
    blocks = section("Deployment guide", *[sentence(f"p{n}", 30) for n in range(5)])

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk.text.startswith("Deployment guide\n\n")
        assert chunk.heading == "Deployment guide"


def test_a_very_long_heading_is_recorded_but_not_repeated_in_the_text():
    heading = words("h", 30)
    blocks = section(heading, words("a", 20))

    chunks = make_chunker().chunk(blocks)

    assert chunks[0].heading == heading
    assert not chunks[0].text.startswith(heading)


def test_text_before_the_first_heading_has_no_heading():
    blocks = [Block("paragraph", words("intro", 15), 1)] + section(
        "First", words("a", 15)
    )

    chunks = make_chunker().chunk(blocks)

    assert chunks[0].heading is None


def test_a_small_trailing_piece_is_merged_instead_of_becoming_a_fragment():
    blocks = section("Title", words("a", 38), words("b", 8))

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) == 1
    assert chunks[0].token_count == 1 + 38 + 8


def test_an_oversized_paragraph_is_split_without_losing_text():
    paragraph = " ".join(sentence(f"s{n}", 30) for n in range(6))
    blocks = section("Title", paragraph)

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) > 1
    assert all(chunk.token_count <= SMALL_CHUNKING.max_tokens for chunk in chunks)
    seen = {word for chunk in chunks for word in chunk.text.split()}
    assert set(paragraph.split()) <= seen


def test_an_oversized_sentence_is_split_by_words():
    blocks = section("Title", words("w", 200) + ".")

    chunks = make_chunker().chunk(blocks)

    assert all(chunk.token_count <= SMALL_CHUNKING.max_tokens for chunk in chunks)
    seen = {word.rstrip(".") for chunk in chunks for word in chunk.text.split()}
    assert set(words("w", 200).split()) <= seen


def test_an_unbroken_string_is_split_by_characters():
    config = ChunkingConfig(target_tokens=40, max_tokens=60, overlap_tokens=0)
    chunker = Chunker(CharCounter(), config, MODEL)
    blob = "x" * 2000

    chunks = chunker.chunk(section(None, blob))

    assert len(chunks) > 1
    assert all(chunk.token_count <= 60 for chunk in chunks)
    assert "".join(chunk.text.replace("\n\n", "") for chunk in chunks) == blob


# Overlap ----------------------------------------------------------------


def test_consecutive_chunks_of_a_section_share_a_bounded_overlap():
    paragraphs = [sentence(f"p{n}", 30) for n in range(6)]
    blocks = section(None, *paragraphs)

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) > 2
    for previous, following in zip(chunks, chunks[1:], strict=False):
        shared = [
            word
            for word in following.text.split()[:10]
            if word in previous.text.split()[-10:]
        ]
        assert shared, "Neighbouring chunks should overlap."
        assert len(shared) <= SMALL_CHUNKING.overlap_tokens


def test_there_is_no_overlap_across_a_section_boundary():
    first = section("First", *[sentence(f"a{n}", 30) for n in range(4)])
    second = section("Second", *[sentence(f"b{n}", 30) for n in range(4)])

    chunks = make_chunker().chunk(document(first, second))

    boundary = next(
        index for index, chunk in enumerate(chunks) if chunk.heading == "Second"
    )
    previous_words = set(chunks[boundary - 1].text.split()[-10:])
    assert not previous_words & set(chunks[boundary].text.split()[:12])


def test_overlap_can_be_disabled():
    config = ChunkingConfig(target_tokens=40, max_tokens=60, overlap_tokens=0)
    blocks = section(None, *[sentence(f"p{n}", 30) for n in range(6)])

    chunks = make_chunker(config).chunk(blocks)

    assert len(chunks) > 2
    for previous, following in zip(chunks, chunks[1:], strict=False):
        assert not set(previous.text.split()) & set(following.text.split())


# Sections ---------------------------------------------------------------


def test_a_tiny_section_is_merged_into_the_previous_one():
    blocks = document(
        section("Alpha", words("a", 30)),
        section("Beta", words("b", 3)),
    )

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) == 1
    assert chunks[0].heading == "Alpha"
    assert "Beta" in chunks[0].text
    assert chunks[0].text.index("Beta") > chunks[0].text.index("a29")


def test_a_tiny_first_section_is_merged_into_the_next_one():
    blocks = document(
        section("Alpha", words("a", 3)),
        section("Beta", words("b", 30)),
    )

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) == 1
    assert chunks[0].heading == "Alpha"
    assert chunks[0].text.index("a2") < chunks[0].text.index("Beta")


def test_a_trailing_heading_without_body_is_kept_as_text():
    blocks = document(
        section("Alpha", words("a", 30)),
        [Block("heading", "Appendix", 2)],
    )

    chunks = make_chunker().chunk(blocks)

    assert "Appendix" in "\n".join(chunk.text for chunk in chunks)


def test_a_document_with_only_a_heading_still_produces_a_chunk():
    chunks = make_chunker().chunk([Block("heading", "Lonely title", 1)])

    assert [chunk.text for chunk in chunks] == ["Lonely title"]
    assert chunks[0].heading is None


def test_consecutive_headings_share_one_section():
    blocks = [
        Block("heading", "Part one", 1),
        Block("heading", "Chapter two", 1),
        Block("paragraph", words("a", 20), 1),
    ]

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) == 1
    assert chunks[0].heading == "Part one > Chapter two"


def test_page_range_covers_the_blocks_in_a_chunk():
    blocks = [
        Block("heading", "Title", 3),
        Block("paragraph", words("a", 12), 3),
        Block("paragraph", words("b", 12), 4),
    ]

    chunks = make_chunker().chunk(blocks)

    assert (chunks[0].page_start, chunks[0].page_end) == (3, 4)


# Identity, determinism and incremental behaviour -------------------------


def test_chunking_is_deterministic():
    blocks = document(
        *[
            section(f"S{n}", *[sentence(f"s{n}p{k}", 30) for k in range(3)])
            for n in range(4)
        ]
    )

    assert make_chunker().chunk(blocks) == make_chunker().chunk(blocks)


def test_identical_chunk_texts_get_distinct_occurrences_and_identities():
    same = section("Same", words("x", 20))

    chunks = make_chunker().chunk(document(same, same))

    assert len(chunks) == 2
    assert chunks[0].content_hash == chunks[1].content_hash
    assert [chunk.occurrence for chunk in chunks] == [0, 1]
    assert chunk_identity(1, chunks[0].content_hash, 0) != chunk_identity(
        1, chunks[1].content_hash, 1
    )


def multi_chunk_section(name, paragraphs=4):
    return section(
        f"Section {name}",
        *[sentence(f"{name}p{n}", 30) for n in range(paragraphs)],
    )


def sections_by_heading(chunks):
    grouped = {}
    for chunk in chunks:
        grouped.setdefault(chunk.heading, []).append(chunk.content_hash)
    return grouped


def test_inserting_a_paragraph_changes_only_its_own_section():
    names = ["A", "B", "C", "D", "E", "F"]
    original = document(*[multi_chunk_section(name) for name in names])
    edited_sections = [multi_chunk_section(name) for name in names]
    edited_sections[2] = section(
        "Section C",
        sentence("Cp0", 30),
        sentence("inserted", 30),
        sentence("Cp1", 30),
        sentence("Cp2", 30),
        sentence("Cp3", 30),
    )
    edited = document(*edited_sections)

    before = sections_by_heading(make_chunker().chunk(original))
    after = sections_by_heading(make_chunker().chunk(edited))

    for name in ["A", "B", "D", "E", "F"]:
        assert after[f"Section {name}"] == before[f"Section {name}"]
    assert after["Section C"] != before["Section C"]


def test_unchanged_chunks_keep_identity_when_indexes_shift():
    names = ["A", "B", "C", "D"]
    original = make_chunker().chunk(
        document(*[multi_chunk_section(name) for name in names])
    )
    edited = make_chunker().chunk(
        document(
            multi_chunk_section("A", paragraphs=8),
            *[multi_chunk_section(name) for name in names[1:]],
        )
    )

    original_by_hash = {chunk.content_hash: chunk for chunk in original}
    reused = [chunk for chunk in edited if chunk.content_hash in original_by_hash]

    assert reused
    assert any(
        chunk.chunk_index != original_by_hash[chunk.content_hash].chunk_index
        for chunk in reused
    ), "Insertion should shift positions while identities stay stable."
    for chunk in reused:
        assert chunk_identity(7, chunk.content_hash, chunk.occurrence) == (
            chunk_identity(
                7,
                original_by_hash[chunk.content_hash].content_hash,
                original_by_hash[chunk.content_hash].occurrence,
            )
        )


def test_modifying_one_paragraph_changes_only_its_own_section():
    names = ["A", "B", "C", "D"]
    original = document(*[multi_chunk_section(name) for name in names])
    modified_sections = [multi_chunk_section(name) for name in names]
    modified_sections[1] = section(
        "Section B",
        sentence("Bp0", 30).replace("Bp0end.", "CHANGED."),
        *[sentence(f"Bp{n}", 30) for n in range(1, 4)],
    )

    before = sections_by_heading(make_chunker().chunk(original))
    after = sections_by_heading(make_chunker().chunk(document(*modified_sections)))

    for name in ["A", "C", "D"]:
        assert after[f"Section {name}"] == before[f"Section {name}"]
    assert after["Section B"] != before["Section B"]


def test_deleting_a_section_removes_only_its_chunks():
    names = ["A", "B", "C", "D"]
    original = make_chunker().chunk(
        document(*[multi_chunk_section(name) for name in names])
    )
    remaining = make_chunker().chunk(
        document(*[multi_chunk_section(name) for name in ["A", "C", "D"]])
    )

    removed = set(hashes(original)) - set(hashes(remaining))
    removed_headings = {
        chunk.heading for chunk in original if chunk.content_hash in removed
    }

    assert removed
    assert removed_headings == {"Section B"}
    assert set(hashes(remaining)) <= set(hashes(original))


def test_chunks_before_an_edit_in_a_long_section_are_unchanged():
    paragraphs = [sentence(f"p{n}", 30) for n in range(12)]
    original = make_chunker().chunk(section("Long", *paragraphs))
    edited_paragraphs = [*paragraphs[:9], sentence("new", 30), *paragraphs[9:]]
    edited = make_chunker().chunk(section("Long", *edited_paragraphs))

    unchanged_prefix = 0
    for old, new in zip(original, edited, strict=False):
        if old.content_hash != new.content_hash:
            break
        unchanged_prefix += 1

    assert unchanged_prefix >= 2


# Configuration ----------------------------------------------------------


def test_chunking_config_validates_its_budgets():
    with pytest.raises(ValueError):
        ChunkingConfig(target_tokens=0, max_tokens=10, overlap_tokens=0)
    with pytest.raises(ValueError):
        ChunkingConfig(target_tokens=50, max_tokens=40, overlap_tokens=0)
    with pytest.raises(ValueError):
        ChunkingConfig(target_tokens=50, max_tokens=60, overlap_tokens=50)
    with pytest.raises(ValueError):
        ChunkingConfig(target_tokens=50, max_tokens=60, overlap_tokens=-1)


def test_chunker_refuses_budgets_that_leave_no_room_for_content():
    config = ChunkingConfig(target_tokens=20, max_tokens=24, overlap_tokens=5)

    with pytest.raises(ValueError, match="too little room"):
        make_chunker(config)


def test_upload_limits_and_model_config_are_validated():
    with pytest.raises(ValueError):
        UploadLimits(
            max_file_bytes=0,
            max_pages=1,
            max_extracted_chars=1,
            max_processing_seconds=1,
        )
    with pytest.raises(ValueError):
        EmbeddingModelConfig(model_name=" ", dimension=4, max_sequence_length=8)
    with pytest.raises(ValueError):
        EmbeddingModelConfig(model_name="m", dimension=0, max_sequence_length=8)


def test_default_configuration_matches_the_approved_starting_values():
    defaults = ChunkingConfig()
    model = EmbeddingModelConfig()

    assert (
        defaults.target_tokens,
        defaults.max_tokens,
        defaults.overlap_tokens,
    ) == (350, 450, 50)
    assert model.model_name == "BAAI/bge-small-en-v1.5"
    assert model.dimension == 384
    assert model.max_sequence_length == 512
