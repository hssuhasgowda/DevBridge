import uuid

import pytest
from sqlalchemy import text

from backend.app.core.unit_of_work import SqlAlchemyUnitOfWork
from backend.app.models import Project
from backend.app.services.answering.answer_service import (
    NO_EVIDENCE_ANSWER,
    AnswerService,
    AskRequest,
)
from backend.app.services.answering.conversation_service import (
    ConversationService,
)
from backend.app.services.answering.errors import (
    ConversationFullError,
    ConversationNotFoundError,
)
from backend.app.services.document_ingestion_service import IngestionGate
from backend.app.services.llm.errors import (
    ContextTooLargeError,
    LLMInvalidResponseError,
    LLMNotConfiguredError,
    LLMRateLimitedError,
    LLMTimeoutError,
)
from backend.app.services.llm.provider import LLMResult
from backend.app.services.llm.tokens import ApproxTokenCounter
from backend.app.services.retrieval.errors import SearchBusyError
from backend.tests.answering_support import (
    FakeLLM,
    FakeSearch,
    make_answer_config,
    make_hit,
    make_llm_config,
)


@pytest.fixture
def project_id(test_project, db_session):
    value = test_project.id
    db_session.rollback()
    return value


def build(db_session, llm, search, *, llm_config=None, gate=None, **answer):
    db_session.rollback()
    return AnswerService(
        uow=SqlAlchemyUnitOfWork(db_session),
        search=search,
        provider=lambda: llm,
        counter=ApproxTokenCounter(),
        llm_config=llm_config or make_llm_config(),
        config=make_answer_config(**answer),
        gate=gate,
    )


def hits():
    return [
        make_hit(1, "Retries use exponential backoff with jitter, three attempts."),
        make_hit(2, "Dead letter queues hold messages after five failed deliveries."),
    ]


def ask(service, question="How do retries work?", **kw):
    return service.ask(AskRequest(question, **kw))


# -- grounded answers --------------------------------------------------------


def test_grounded_answer_with_validated_structured_citations(db_session, project_id):
    llm = FakeLLM(
        "Retries use exponential backoff [S1]. "
        "Failed messages go to a dead letter queue [S2]."
    )
    service = build(db_session, llm, FakeSearch(hits(), project_id))

    result = ask(service, project_id=project_id)

    assert result.status == "answered" and result.reason is None
    assert [c.source_id for c in result.citations] == ["S1", "S2"]
    first = result.citations[0]
    assert (first.document_name, first.page_start, first.heading) == (
        "doc1.pdf",
        1,
        "Heading 1",
    )
    assert first.document_id == 1 and first.excerpt.startswith("Retries use")
    assert result.related_sources == []
    assert result.generation["model"] == "claude-haiku-4-5-20251001"
    assert result.generation["provider_input_tokens"] == 111
    assert result.generation["estimated_tokens"]["total"] > 0
    assert result.retrieval["evidence_used"] == 2
    assert result.degraded == []


def test_model_receives_only_selected_evidence_and_question(db_session, project_id):
    llm = FakeLLM("Answer [S1].")
    ask(build(db_session, llm, FakeSearch(hits(), project_id)), project_id=project_id)
    request = llm.requests[0]
    assert "exponential backoff" in request.user
    assert "<question>\nHow do retries work?\n</question>" in request.user
    assert "backoff" not in request.system
    assert request.temperature == 0.0 and request.max_output_tokens == 512


def test_retrieval_uses_existing_search_with_filters_and_flags(db_session, project_id):
    search = FakeSearch(hits(), project_id)
    service = build(db_session, FakeLLM("A [S1]."), search)
    ask(service, project_id=project_id, document_ids=(1, 2), rerank=False)
    sent = search.requests[0]
    assert (sent.project_id, sent.document_ids, sent.rerank) == (
        project_id,
        (1, 2),
        False,
    )
    assert sent.limit == make_answer_config().retrieval_limit


def test_search_degradation_is_passed_through(db_session, project_id):
    service = build(
        db_session,
        FakeLLM("A [S1]."),
        FakeSearch(hits(), project_id, degraded=["sparse_unavailable"]),
    )
    assert "sparse_unavailable" in ask(service, project_id=project_id).degraded


def test_truncated_answer_is_flagged(db_session, project_id):
    reply = LLMResult("Partial [S1]", "m", stop_reason="max_tokens")
    service = build(db_session, FakeLLM(reply), FakeSearch(hits(), project_id))
    assert "answer_truncated" in ask(service, project_id=project_id).degraded


# -- insufficient evidence and rejection ----------------------------------------


def test_no_hits_returns_fallback_without_calling_the_model(db_session, project_id):
    llm = FakeLLM("should not be used")
    result = ask(
        build(db_session, llm, FakeSearch([], project_id)), project_id=project_id
    )
    assert result.status == "insufficient_evidence"
    assert result.reason == "no_relevant_evidence"
    assert result.answer == NO_EVIDENCE_ANSWER
    assert llm.requests == [] and not result.generation["called_model"]
    assert result.citations == []


def test_only_low_relevance_hits_also_skip_the_model(db_session, project_id):
    llm = FakeLLM("x")
    weak = [make_hit(1, "unrelated text here", reranker_score=-10.0)]
    result = ask(
        build(db_session, llm, FakeSearch(weak, project_id)), project_id=project_id
    )
    assert result.status == "insufficient_evidence" and llm.requests == []


def test_model_declining_returns_fallback_and_keeps_sources(db_session, project_id):
    service = build(
        db_session, FakeLLM("INSUFFICIENT_EVIDENCE"), FakeSearch(hits(), project_id)
    )
    result = ask(service, project_id=project_id)
    assert (result.status, result.reason) == ("insufficient_evidence", "model_declined")
    assert result.answer == NO_EVIDENCE_ANSWER
    assert result.citations == []
    assert [s.source_id for s in result.related_sources] == ["S1", "S2"]


def test_answer_without_valid_citation_is_rejected(db_session, project_id):
    service = build(
        db_session,
        FakeLLM("Retries work fine, trust me."),
        FakeSearch(hits(), project_id),
    )
    result = ask(service, project_id=project_id)
    assert (result.status, result.reason) == ("insufficient_evidence", "uncited_answer")
    assert "trust me" not in result.answer
    assert result.related_sources


def test_invalid_citation_removed_valid_kept_and_reported(db_session, project_id):
    service = build(
        db_session,
        FakeLLM("Backoff is used [S1]. Also [S9] something."),
        FakeSearch(hits(), project_id),
    )
    result = ask(service, project_id=project_id)
    assert result.status == "answered"
    assert [c.source_id for c in result.citations] == ["S1"]
    assert "S9" not in result.answer
    assert result.generation["invalid_citations_removed"] == ["S9"]
    assert "invalid_citations_removed" in result.degraded


def test_only_invalid_citations_means_rejection(db_session, project_id):
    service = build(db_session, FakeLLM("Claim [S4]."), FakeSearch(hits(), project_id))
    result = ask(service, project_id=project_id)
    assert result.reason == "uncited_answer" and result.citations == []


def test_fabricated_ticket_id_is_rejected(db_session, project_id):
    service = build(
        db_session,
        FakeLLM("Tracked in ERSL-7777 [S1]."),
        FakeSearch(hits(), project_id),
    )
    result = ask(service, project_id=project_id)
    assert (
        result.reason == "unsupported_identifier" and "ERSL-7777" not in result.answer
    )


def test_identifier_present_in_evidence_is_accepted(db_session, project_id):
    ticket = [
        make_hit(1, "ERSL-1045 covers the export failure.", identifiers=("ERSL-1045",))
    ]
    service = build(
        db_session,
        FakeLLM("ERSL-1045 covers the export failure [S1]."),
        FakeSearch(ticket, project_id),
    )
    assert ask(service, "Find ERSL-1045", project_id=project_id).status == "answered"


# -- provider and retrieval failures ---------------------------------------------


@pytest.mark.parametrize(
    "error", [LLMTimeoutError(), LLMRateLimitedError(), LLMInvalidResponseError()]
)
def test_provider_errors_propagate_and_nothing_is_stored(db_session, project_id, error):
    service = build(db_session, FakeLLM(error), FakeSearch(hits(), project_id))
    with pytest.raises(type(error)):
        ask(service, project_id=project_id)
    db_session.rollback()
    assert db_session.scalar(text("select count(*) from conversations")) == 0


def test_missing_provider_is_not_configured(db_session, project_id):
    service = build(db_session, None, FakeSearch(hits(), project_id))
    with pytest.raises(LLMNotConfiguredError):
        ask(service, project_id=project_id)


def test_retrieval_errors_propagate(db_session, project_id):
    service = build(db_session, FakeLLM("x"), FakeSearch(error=SearchBusyError()))
    with pytest.raises(SearchBusyError):
        ask(service, project_id=project_id)


def test_oversize_question_is_a_context_error(db_session, project_id):
    llm_config = make_llm_config(context_window=1500, max_output_tokens=200)
    service = build(
        db_session, FakeLLM("x"), FakeSearch(hits(), project_id), llm_config=llm_config
    )
    with pytest.raises(ContextTooLargeError):
        ask(service, "why " * 1500, project_id=project_id)


def test_ask_gate_limits_concurrency(db_session, project_id):
    gate = IngestionGate(1, SearchBusyError)
    service = build(
        db_session, FakeLLM("A [S1]."), FakeSearch(hits(), project_id), gate=gate
    )
    with gate.slot(), pytest.raises(SearchBusyError):
        ask(service, project_id=project_id)
    assert ask(service, project_id=project_id).status == "answered"


# -- conversations ----------------------------------------------------------------


def test_first_ask_creates_conversation_and_stores_both_turns(db_session, project_id):
    service = build(
        db_session, FakeLLM("Backoff [S1]."), FakeSearch(hits(), project_id)
    )
    result = ask(service, project_id=project_id)

    stored = ConversationService(SqlAlchemyUnitOfWork(db_session)).get(
        result.conversation_id, project_id
    )
    assert [(m.sequence, m.role) for m in stored.messages] == [
        (1, "user"),
        (2, "assistant"),
    ]
    assert stored.messages[0].content == "How do retries work?"
    details = stored.messages[1].details
    assert details["status"] == "answered"
    assert details["citations"][0]["document_name"] == "doc1.pdf"


def test_follow_up_sends_history_separately_from_evidence(db_session, project_id):
    llm = FakeLLM("Backoff [S1].", "Three attempts [S1].")
    search = FakeSearch(hits(), project_id)
    service = build(db_session, llm, search)
    first = ask(service, project_id=project_id)

    second = ask(
        service, "And how many attempts?", conversation_id=first.conversation_id
    )

    assert second.conversation_id == first.conversation_id
    user = llm.requests[1].user
    assert "<recent_conversation>" in user
    assert "[user] How do retries work?" in user
    assert "[assistant] Backoff." in user and "[S1]" not in user.split("<evidence>")[0]
    history_part, rest = user.split("<evidence>", 1)
    assert "exponential backoff" not in history_part and "exponential backoff" in rest
    assert "NOT evidence" in llm.requests[1].system
    stored = ConversationService(SqlAlchemyUnitOfWork(db_session)).get(
        first.conversation_id, project_id
    )
    assert [m.sequence for m in stored.messages] == [1, 2, 3, 4]


def test_short_follow_up_borrows_previous_question_for_retrieval(
    db_session, project_id
):
    search = FakeSearch(hits(), project_id)
    service = build(db_session, FakeLLM("A [S1]."), search)
    first = ask(service, "How do invoice retries work?", project_id=project_id)
    ask(service, "and attempts?", conversation_id=first.conversation_id)
    assert search.requests[1].query == "How do invoice retries work? and attempts?"
    assert search.requests[0].query == "How do invoice retries work?"


def test_conversation_is_project_scoped(db_session, project_id):
    other = Project(name="Other", description="x")
    db_session.add(other)
    db_session.flush()
    other_id = other.id
    db_session.commit()
    service = build(db_session, FakeLLM("A [S1]."), FakeSearch(hits(), project_id))
    first = ask(service, project_id=project_id)

    with pytest.raises(ConversationNotFoundError):
        ask(
            service, "again", project_id=other_id, conversation_id=first.conversation_id
        )
    with pytest.raises(ConversationNotFoundError):
        ConversationService(SqlAlchemyUnitOfWork(db_session)).get(
            first.conversation_id, other_id
        )
    with pytest.raises(ConversationNotFoundError):
        ask(service, "again", project_id=project_id, conversation_id=uuid.uuid4())


def test_other_project_history_never_reaches_prompt(db_session, project_id):
    other = Project(name="Other", description="x")
    db_session.add(other)
    db_session.flush()
    other_id = other.id
    db_session.commit()
    llm = FakeLLM("A [S1].")
    service = build(db_session, llm, FakeSearch(hits(), project_id))
    ask(service, "secret-topic-zebra question", project_id=other_id)
    ask(service, "plain question", project_id=project_id)
    assert "secret-topic-zebra" not in llm.requests[1].user


def test_deleted_conversation_is_gone_but_rows_remain(db_session, project_id):
    service = build(db_session, FakeLLM("A [S1]."), FakeSearch(hits(), project_id))
    first = ask(service, project_id=project_id)
    conversations = ConversationService(SqlAlchemyUnitOfWork(db_session))
    conversations.delete(first.conversation_id, project_id)

    with pytest.raises(ConversationNotFoundError):
        conversations.get(first.conversation_id, project_id)
    with pytest.raises(ConversationNotFoundError):
        ask(
            service,
            "more",
            project_id=project_id,
            conversation_id=first.conversation_id,
        )
    db_session.rollback()
    assert db_session.scalar(text("select count(*) from conversation_messages")) == 2


def test_conversation_message_cap(db_session, project_id):
    service = build(
        db_session,
        FakeLLM("A [S1]."),
        FakeSearch(hits(), project_id),
        max_conversation_messages=4,
    )
    first = ask(service, project_id=project_id)
    ask(service, "second", conversation_id=first.conversation_id)
    with pytest.raises(ConversationFullError):
        ask(service, "third", conversation_id=first.conversation_id)


# -- rolling summary ---------------------------------------------------------------


def test_summary_is_written_when_older_turns_pile_up_and_is_not_evidence(
    db_session, project_id
):
    llm = FakeLLM("A [S1].")
    service = build(
        db_session,
        llm,
        FakeSearch(hits(), project_id),
        recent_messages=2,
        summary_trigger_messages=4,
    )
    first = ask(service, "q one about retries", project_id=project_id)
    cid = first.conversation_id
    ask(service, "q two about queues", conversation_id=cid)
    llm.replies = ["Summary: user asked about retries and queues."]
    ask_result = ask(service, "q three about indexes", conversation_id=cid)
    assert "summary_unavailable" not in ask_result.degraded

    # The summary call used the summary prompt, not the answer prompt.
    assert any("compress an earlier part" in r.system for r in llm.requests)
    stored = ConversationService(SqlAlchemyUnitOfWork(db_session)).get(cid, project_id)
    assert stored.summary and "retries" in stored.summary
    assert len(stored.messages) == 6  # full history kept

    llm.replies = ["Next [S1]."]
    ask(service, "q four", conversation_id=cid)
    last = llm.requests[-1]
    assert "<conversation_summary>" in last.user
    assert last.user.index("<conversation_summary>") < last.user.index("<evidence>")


def test_summary_failure_does_not_fail_the_answer(db_session, project_id):
    llm = FakeLLM("A [S1].")
    service = build(
        db_session,
        llm,
        FakeSearch(hits(), project_id),
        recent_messages=2,
        summary_trigger_messages=4,
    )
    first = ask(service, "q one", project_id=project_id)
    ask(service, "q two", conversation_id=first.conversation_id)
    llm.replies = ["A [S1]."]
    # third ask: answer succeeds, then summary call raises
    llm.replies = ["Answer [S1].", LLMTimeoutError()]
    result = ask(service, "q three", conversation_id=first.conversation_id)
    assert result.status == "answered"
    assert "summary_unavailable" in result.degraded


# -- token preflight -----------------------------------------------------------------


class CountingLLM(FakeLLM):
    """Provider whose exact count is a multiple of the local estimate."""

    def __init__(self, *replies, factor=1.0, count_error=None):
        super().__init__(*replies)
        self.factor = factor
        self.count_error = count_error
        self.counted: list[int] = []

    def count_tokens(self, system, user):
        if self.count_error:
            raise self.count_error
        value = int(ApproxTokenCounter().count(system + user) * self.factor)
        self.counted.append(value)
        return value


def preflight_config(**kw):
    return make_llm_config(token_preflight=True, **kw)


def test_preflight_is_off_by_default_and_makes_no_count_call(db_session, project_id):
    llm = CountingLLM("A [S1].")
    ask(build(db_session, llm, FakeSearch(hits(), project_id)), project_id=project_id)
    assert llm.counted == []


def test_preflight_records_exact_count(db_session, project_id):
    llm = CountingLLM("A [S1].")
    service = build(
        db_session, llm, FakeSearch(hits(), project_id), llm_config=preflight_config()
    )
    result = ask(service, project_id=project_id)
    assert result.generation["preflight_input_tokens"] == llm.counted[-1]
    assert result.generation["token_estimate_scale"] == 1.0


def test_preflight_shrinks_context_when_estimate_was_too_low(db_session, project_id):
    many = [
        make_hit(i, f"distinct passage {i} " + "alpha " * 80 + f"u{i}")
        for i in range(1, 7)
    ]
    llm_config = preflight_config(context_window=3000, max_output_tokens=200)
    llm = CountingLLM("A [S1].", factor=1.8)
    service = build(
        db_session,
        llm,
        FakeSearch(many, project_id),
        llm_config=llm_config,
        evidence_token_budget=5000,
    )
    result = ask(service, project_id=project_id)
    assert result.generation["token_estimate_scale"] > 1.0
    assert llm.counted[-1] <= result.generation["input_limit"]
    assert result.retrieval["evidence_used"] < 6


def test_preflight_still_over_limit_is_a_context_error(db_session, project_id):
    llm = CountingLLM("A [S1].", factor=50.0)
    service = build(
        db_session,
        llm,
        FakeSearch(hits(), project_id),
        llm_config=preflight_config(context_window=3000, max_output_tokens=200),
    )
    with pytest.raises(ContextTooLargeError):
        ask(service, project_id=project_id)
    assert llm.requests == []


def test_preflight_failure_falls_back_to_estimate_and_is_reported(
    db_session, project_id
):
    llm = CountingLLM("A [S1].", count_error=LLMTimeoutError())
    service = build(
        db_session, llm, FakeSearch(hits(), project_id), llm_config=preflight_config()
    )
    result = ask(service, project_id=project_id)
    assert result.status == "answered"
    assert "token_preflight_unavailable" in result.degraded
    assert result.generation["preflight_input_tokens"] is None


def test_preflight_unsupported_provider_is_reported(db_session, project_id):
    service = build(
        db_session,
        FakeLLM("A [S1]."),
        FakeSearch(hits(), project_id),
        llm_config=preflight_config(),
    )
    assert "token_preflight_unavailable" in ask(service, project_id=project_id).degraded


# -- groundedness reporting and identifier policy -----------------------------------


def test_unsupported_number_and_uncited_sentence_are_reported_on_answered(
    db_session, project_id
):
    reply = "Backoff uses 7 attempts [S1]. Nobody knows why it was chosen."
    result = ask(
        build(db_session, FakeLLM(reply), FakeSearch(hits(), project_id)),
        project_id=project_id,
    )
    assert result.status == "answered"
    assert {"unsupported_numbers", "uncited_statements"} <= set(result.degraded)
    assert result.generation["unsupported_numbers"] == ["7"]


def test_identifier_from_earlier_user_turn_is_allowed_but_not_from_assistant(
    db_session, project_id
):
    llm = FakeLLM("Tracked as ERSL-1045 [S1].", "Fix tracked as ERSL-1045 [S1].")
    service = build(db_session, llm, FakeSearch(hits(), project_id))
    first = ask(service, "What about ticket ERSL-1045 retries?", project_id=project_id)
    ok = ask(service, "and its fix?", conversation_id=first.conversation_id)
    assert ok.status == "answered"  # the user wrote ERSL-1045 earlier

    llm.replies = ["See ERSL-2222 [S1].", "Again ERSL-2222 [S1]."]
    a = ask(
        service, "Where is the retry documented?", conversation_id=first.conversation_id
    )
    assert a.reason == "unsupported_identifier"  # invented by the model
    b = ask(service, "What did you say before?", conversation_id=first.conversation_id)
    assert b.reason == "unsupported_identifier"  # assistant history is not evidence


# -- conversation history verification ----------------------------------------------


def test_older_detail_is_retrieved_into_prompt_when_relevant(db_session, project_id):
    llm = FakeLLM("A [S1].")
    service = build(
        db_session,
        llm,
        FakeSearch(hits(), project_id),
        recent_messages=2,
        relevant_older_messages=1,
        summary_trigger_messages=50,
    )
    first = ask(
        service,
        "Which cron expression schedules the nightly billing export?",
        project_id=project_id,
    )
    cid = first.conversation_id
    for topic in ("alpha", "bravo", "charlie"):
        ask(service, f"unrelated {topic} filler question", conversation_id=cid)

    ask(
        service,
        "Remind me which cron expression schedules the billing export",
        conversation_id=cid,
    )

    user = llm.requests[-1].user
    assert "<earlier_messages>" in user
    assert "nightly billing export" in user
    assert "bravo filler" not in user


def test_summary_never_replaces_or_edits_stored_messages(db_session, project_id):
    llm = FakeLLM("A [S1].")
    service = build(
        db_session,
        llm,
        FakeSearch(hits(), project_id),
        recent_messages=2,
        summary_trigger_messages=4,
    )
    first = ask(service, "q one", project_id=project_id)
    cid = first.conversation_id
    ask(service, "q two", conversation_id=cid)
    conversations = ConversationService(SqlAlchemyUnitOfWork(db_session))
    before = [
        (m.sequence, m.role, m.content)
        for m in conversations.get(cid, project_id).messages
    ]

    llm.replies = ["A [S1].", "Short summary [S1]."]
    ask(service, "q three", conversation_id=cid)

    after = conversations.get(cid, project_id)
    assert after.summary == "Short summary."  # markers stripped, not evidence
    assert [(m.sequence, m.role, m.content) for m in after.messages][
        : len(before)
    ] == before
    assert len(after.messages) == len(before) + 2


def test_summary_is_labelled_history_and_cannot_be_cited_as_evidence(
    db_session, project_id
):
    llm = FakeLLM("A [S1].")
    service = build(
        db_session,
        llm,
        FakeSearch(hits(), project_id),
        recent_messages=2,
        summary_trigger_messages=4,
    )
    first = ask(service, "q one", project_id=project_id)
    cid = first.conversation_id
    ask(service, "q two", conversation_id=cid)
    llm.replies = ["A [S1].", "User asked about retries."]
    ask(service, "q three", conversation_id=cid)

    llm.replies = ["From the summary [S3] and sources [S1]."]
    result = ask(service, "q four", conversation_id=cid)
    assert [c.source_id for c in result.citations] == ["S1"]
    assert result.generation["invalid_citations_removed"] == ["S3"]
    assert "<conversation_summary>" in llm.requests[-1].user


def test_delete_with_wrong_project_is_refused_and_keeps_conversation(
    db_session, project_id
):
    other = Project(name="Other", description="x")
    db_session.add(other)
    db_session.flush()
    other_id = other.id
    db_session.commit()
    service = build(db_session, FakeLLM("A [S1]."), FakeSearch(hits(), project_id))
    first = ask(service, project_id=project_id)
    conversations = ConversationService(SqlAlchemyUnitOfWork(db_session))

    with pytest.raises(ConversationNotFoundError):
        conversations.delete(first.conversation_id, other_id)
    assert conversations.get(first.conversation_id, project_id).messages
