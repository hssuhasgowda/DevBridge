import pytest

from backend.app.services.retrieval.query_processing import (
    QueryKind,
    QueryProcessor,
    normalise_query,
)

PROJECTS = {"ERSL": 7, "Billing Core": 9}


def process(query, projects=PROJECTS):
    return QueryProcessor(lambda: projects).process(query)


def test_normalise_collapses_whitespace_and_unicode():
    assert normalise_query("  What   is\tCQRS \n") == "What is CQRS"
    assert normalise_query("café") == "café"


@pytest.mark.parametrize(
    "query",
    [
        "What is CQRS",
        "Explain event sourcing",
        "How does dependency injection work",
        "What is UTF-8",
    ],
)
def test_plain_questions_are_simple_and_not_decomposed(query):
    result = process(query)
    assert result.kind is QueryKind.SIMPLE
    assert result.subqueries == ()
    assert result.retrieval_queries == (result.search_text,)


def test_identifier_query_is_specific_and_keeps_identifier():
    result = process("Find ticket ersl-1045")
    assert result.kind is QueryKind.SPECIFIC
    assert result.identifiers == ("ERSL-1045",)


def test_known_project_phrase_is_resolved_and_removed():
    result = process("Show invoice calculation issues in ERSL")
    assert result.kind is QueryKind.SPECIFIC
    assert result.project_id == 7
    assert result.project_name == "ERSL"
    assert "ERSL" not in result.search_text


def test_unknown_project_is_never_guessed():
    result = process("Show invoice calculation issues in NOSUCH")
    assert result.project_id is None


def test_project_lookup_skipped_without_project_hint():
    calls = []
    processor = QueryProcessor(lambda: calls.append(1) or PROJECTS)
    processor.process("What is CQRS")
    assert calls == []


def test_multi_part_request_is_decomposed_and_original_preserved():
    query = (
        "Find duplicate invoice generation issues, their fixes and "
        "reusable implementations."
    )
    result = process(query)
    assert result.kind is QueryKind.COMPLEX
    assert 2 <= len(result.subqueries) <= 3
    assert result.original == query
    assert result.retrieval_queries[0] == result.search_text
    assert len(set(q.casefold() for q in result.retrieval_queries)) == len(
        result.retrieval_queries
    )


def test_compare_request_yields_one_subquery_per_side():
    result = process(
        "Compare previous solutions for SQL timeout and transaction retry problems."
    )
    assert result.kind is QueryKind.COMPLEX
    assert len(result.subqueries) == 2


def test_cause_and_fix_phrase_is_not_over_split():
    result = process("What are the causes and fixes of duplicate invoices")
    assert result.subqueries == ()


def test_original_is_not_altered():
    raw = "  What   is CQRS  "
    assert process(raw).original == raw
