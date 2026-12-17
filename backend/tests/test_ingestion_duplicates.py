from backend.app.services.ingestion.duplicates import (
    CurrentVersion,
    UploadDecision,
    decide_upload,
)

HASH_A, HASH_B = "a" * 64, "b" * 64
FILE_1, FILE_2, FILE_3 = "1" * 64, "2" * 64, "3" * 64


def current(content, file=FILE_1, number=1):
    return CurrentVersion(number, file, content)


def test_first_upload_creates_a_document():
    decision = decide_upload(None, file_sha256=FILE_1, content_sha256=HASH_A)

    assert decision is UploadDecision.NEW_DOCUMENT
    assert decision.creates_version


def test_byte_identical_upload_creates_nothing():
    decision = decide_upload(current(HASH_A), file_sha256=FILE_1, content_sha256=HASH_A)

    assert decision is UploadDecision.UNCHANGED_FILE
    assert not decision.creates_version


def test_same_content_from_different_bytes_creates_nothing():
    decision = decide_upload(current(HASH_A), file_sha256=FILE_2, content_sha256=HASH_A)

    assert decision is UploadDecision.UNCHANGED_CONTENT
    assert not decision.creates_version


def test_changed_content_creates_a_version():
    decision = decide_upload(current(HASH_A), file_sha256=FILE_2, content_sha256=HASH_B)

    assert decision is UploadDecision.NEW_VERSION
    assert decision.creates_version


def test_identical_bytes_with_new_content_reingests():
    decision = decide_upload(current(HASH_A), file_sha256=FILE_1, content_sha256=HASH_B)

    assert decision is UploadDecision.NEW_VERSION


def test_reverting_to_earlier_content_creates_a_new_version():
    # History is A (v1), B (v2). The active content is B, so A is a change.
    decision = decide_upload(
        current(HASH_B, FILE_2, number=2),
        file_sha256=FILE_3,
        content_sha256=HASH_A,
    )

    assert decision is UploadDecision.NEW_VERSION


def test_a_b_a_b_sequence_only_skips_unchanged_active_content():
    history: list[CurrentVersion] = []
    uploads = [
        (HASH_A, FILE_1, UploadDecision.NEW_DOCUMENT),
        (HASH_A, FILE_1, UploadDecision.UNCHANGED_FILE),
        (HASH_B, FILE_2, UploadDecision.NEW_VERSION),
        (HASH_A, FILE_1, UploadDecision.NEW_VERSION),
        (HASH_A, FILE_3, UploadDecision.UNCHANGED_CONTENT),
        (HASH_B, FILE_2, UploadDecision.NEW_VERSION),
    ]

    for content, file, expected in uploads:
        latest = history[-1] if history else None
        decision = decide_upload(latest, file_sha256=file, content_sha256=content)
        assert decision is expected
        if decision.creates_version:
            history.append(CurrentVersion(len(history) + 1, file, content))

    assert [v.content_sha256 for v in history] == [
        HASH_A,
        HASH_B,
        HASH_A,
        HASH_B,
    ]
