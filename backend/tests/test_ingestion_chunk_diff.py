from backend.app.repositories.document_repository import StoredChunk
from backend.app.services.ingestion.chunk_diff import (
    desired_chunks,
    plan_chunks,
)
from backend.app.services.ingestion.structure import Block
from backend.tests.ingestion_fakes import sentence
from backend.tests.ingestion_support import doc_a, make_prepared, section_blocks

DOCUMENT_ID = 5
MODEL = "fake-model"


def stored_from(chunks, model=MODEL, index_shift=0):
    result = {}
    for item in desired_chunks(DOCUMENT_ID, chunks):
        chunk = item.chunk
        result[item.id] = StoredChunk(
            id=item.id,
            content_hash=chunk.content_hash,
            occurrence=chunk.occurrence,
            chunk_index=chunk.chunk_index + index_shift,
            text=chunk.text,
            token_count=chunk.token_count,
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            heading=chunk.heading,
            embedding_model=model,
            vector_state="synced",
            version_number=1,
        )
    return result


def plan_for(old_blocks, new_blocks, model=MODEL):
    old = make_prepared(old_blocks).chunks
    new = make_prepared(new_blocks).chunks
    return plan_chunks(desired_chunks(DOCUMENT_ID, new), stored_from(old), model)


def test_first_version_adds_everything():
    chunks = make_prepared(doc_a()).chunks

    plan = plan_chunks(desired_chunks(DOCUMENT_ID, chunks), {}, MODEL)

    assert len(plan.add) == len(chunks)
    assert not plan.keep and not plan.remove and not plan.stale


def test_identical_document_keeps_everything():
    plan = plan_for(doc_a(), doc_a())

    assert not plan.add and not plan.remove
    assert len(plan.keep) == len(make_prepared(doc_a()).chunks)


def test_modified_section_replaces_only_its_chunks():
    changed = []
    for name in ("A", "B", "C", "D"):
        blocks = section_blocks(name)
        if name == "C":
            blocks[2] = Block("paragraph", sentence("edited", 30), 1)
        changed.extend(blocks)

    plan = plan_for(doc_a(), changed)

    assert plan.add and plan.remove
    assert {item.chunk.heading for item in plan.add} == {"Section C"}
    kept_headings = {item.chunk.heading for item in plan.keep}
    assert {"Section A", "Section B", "Section D"} <= kept_headings


def test_appended_paragraph_only_adds():
    appended = [
        block
        for name in ("A", "B", "C", "D")
        for block in section_blocks(name, paragraphs=5 if name == "C" else 4)
    ]

    plan = plan_for(doc_a(), appended)

    assert plan.add and not plan.remove


def test_deleted_section_only_removes():
    without_b = [block for name in ("A", "C", "D") for block in section_blocks(name)]

    plan = plan_for(doc_a(), without_b)

    assert not plan.add
    assert plan.remove
    assert len(plan.keep) + len(plan.remove) == len(make_prepared(doc_a()).chunks)


def test_identity_ignores_position():
    old = make_prepared(doc_a()).chunks
    shifted = stored_from(old, index_shift=100)

    plan = plan_chunks(desired_chunks(DOCUMENT_ID, old), shifted, MODEL)

    assert not plan.add and not plan.remove


def test_vectors_from_another_model_are_marked_stale():
    old = make_prepared(doc_a()).chunks
    stored = stored_from(old, model="older-model")

    plan = plan_chunks(desired_chunks(DOCUMENT_ID, old), stored, MODEL)

    assert plan.stale == {item.id for item in plan.keep}
    assert not plan.add and not plan.remove


def test_identical_chunks_stay_distinct_by_occurrence():
    repeated = section_blocks("Same", 1) * 2
    chunks = make_prepared(repeated).chunks

    items = desired_chunks(DOCUMENT_ID, chunks)

    assert len({item.id for item in items}) == len(chunks) == 2
