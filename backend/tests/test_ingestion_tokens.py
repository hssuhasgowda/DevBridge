import pytest
from tokenizers import Tokenizer, models, pre_tokenizers
from tokenizers.processors import TemplateProcessing

from backend.app.core.ingestion_config import (
    ChunkingConfig,
    EmbeddingModelConfig,
)
from backend.app.services.ingestion.chunker import Chunker
from backend.app.services.ingestion.tokens import HuggingFaceTokenCounter
from backend.tests.ingestion_fakes import WordCounter


def build_local_tokenizer(*, truncate: bool = False) -> Tokenizer:
    """A tiny offline word-level tokenizer with BERT-style special tokens."""

    vocabulary = {"[UNK]": 0, "[CLS]": 1, "[SEP]": 2}
    tokenizer = Tokenizer(models.WordLevel(vocabulary, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.post_processor = TemplateProcessing(
        single="[CLS] $A [SEP]",
        special_tokens=[("[CLS]", 1), ("[SEP]", 2)],
    )
    if truncate:
        tokenizer.enable_truncation(max_length=5)
    return tokenizer


def test_content_tokens_exclude_special_tokens():
    counter = HuggingFaceTokenCounter(build_local_tokenizer())

    assert counter.count("alpha beta gamma") == 3
    assert counter.count("") == 0


def test_special_token_overhead_is_measured_from_the_tokenizer():
    counter = HuggingFaceTokenCounter(build_local_tokenizer())

    assert counter.special_token_count == 2


def test_counts_are_not_silently_truncated_at_the_model_limit():
    counter = HuggingFaceTokenCounter(build_local_tokenizer(truncate=True))

    assert counter.count(" ".join(["word"] * 100)) == 100


def test_tokenizer_loads_from_a_local_model_directory(tmp_path):
    build_local_tokenizer().save(str(tmp_path / "tokenizer.json"))

    counter = HuggingFaceTokenCounter.from_pretrained(str(tmp_path))

    assert counter.count("one two three four") == 4
    assert counter.special_token_count == 2


def test_chunker_accounts_for_special_tokens_in_the_sequence_limit():
    model = EmbeddingModelConfig(
        model_name="m", dimension=4, max_sequence_length=100
    )
    config = ChunkingConfig(target_tokens=60, max_tokens=99, overlap_tokens=5)

    with pytest.raises(ValueError, match="special tokens"):
        Chunker(WordCounter(), config, model)

    Chunker(
        WordCounter(),
        ChunkingConfig(target_tokens=60, max_tokens=98, overlap_tokens=5),
        model,
    )
