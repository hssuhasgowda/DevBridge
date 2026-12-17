import logging

import numpy as np
import pytest

from backend.app.core.ingestion_config import EmbeddingModelConfig
from backend.app.services.ingestion.embedding import (
    SentenceTransformerEmbedder,
    validate_embeddings,
)
from backend.app.services.ingestion.errors import EmbeddingFailedError

CONFIG = EmbeddingModelConfig(
    model_name="fake/model", dimension=4, max_sequence_length=128
)


class FakeSentenceModel:
    def __init__(self, dimension=4, output=None, error=None):
        self._dimension = dimension
        self._output = output
        self._error = error
        self.max_seq_length = 512
        self.encode_calls = []

    def get_embedding_dimension(self):
        return self._dimension

    def encode(self, texts, **options):
        self.encode_calls.append((list(texts), options))
        if self._error:
            raise self._error
        if self._output is not None:
            return self._output
        return np.tile(np.array([0.5, 0.5, 0.5, 0.5]), (len(texts), 1))


def embedder_for(model, **options):
    loads = []

    def factory(name):
        loads.append(name)
        return model

    return SentenceTransformerEmbedder(CONFIG, model_factory=factory, **options), loads


def test_valid_vectors_are_returned_as_plain_floats():
    vectors = validate_embeddings(
        [[1, 0, 0, 0], [0.5, 0.5, 0, 0]], count=2, dimension=4
    )

    assert vectors == [[1.0, 0.0, 0.0, 0.0], [0.5, 0.5, 0.0, 0.0]]


@pytest.mark.parametrize(
    ("vectors", "count"),
    [
        ([[1, 0, 0, 0]], 2),
        ([[1, 0, 0]], 1),
        ([[1, 0, 0, 0, 0]], 1),
        ([[1, float("nan"), 0, 0]], 1),
        ([[1, float("inf"), 0, 0]], 1),
        ([[1, float("-inf"), 0, 0]], 1),
        ([[0, 0, 0, 0]], 1),
    ],
    ids=[
        "wrong-count",
        "too-short",
        "too-long",
        "nan",
        "inf",
        "negative-inf",
        "all-zero",
    ],
)
def test_unusable_vectors_are_rejected(vectors, count):
    with pytest.raises(EmbeddingFailedError):
        validate_embeddings(vectors, count=count, dimension=4)


def test_model_loads_once_at_construction_with_the_configured_name():
    model = FakeSentenceModel()

    embedder, loads = embedder_for(model)
    embedder.embed_documents(["a"])
    embedder.embed_documents(["b"])

    assert loads == ["fake/model"]
    assert embedder.model_name == "fake/model"
    assert embedder.dimension == 4


def test_sequence_limit_is_applied_to_the_model():
    model = FakeSentenceModel()

    embedder_for(model)

    assert model.max_seq_length == 128


def test_dimension_mismatch_is_rejected_at_load():
    with pytest.raises(ValueError, match="dimensions"):
        embedder_for(FakeSentenceModel(dimension=5))


def test_embedding_is_batched_and_normalised_by_the_model():
    model = FakeSentenceModel()
    embedder, _ = embedder_for(model, batch_size=7)

    vectors = embedder.embed_documents(["one", "two", "three"])

    assert len(vectors) == 3
    texts, options = model.encode_calls[0]
    assert texts == ["one", "two", "three"]
    assert options["batch_size"] == 7
    assert options["normalize_embeddings"] is True
    assert options["convert_to_numpy"] is True


def test_empty_input_does_not_call_the_model():
    model = FakeSentenceModel()
    embedder, _ = embedder_for(model)

    assert embedder.embed_documents([]) == []
    assert model.encode_calls == []


def test_non_finite_model_output_is_rejected():
    model = FakeSentenceModel(output=np.array([[0.1, np.nan, 0.1, 0.1]]))
    embedder, _ = embedder_for(model)

    with pytest.raises(EmbeddingFailedError):
        embedder.embed_documents(["text"])


def test_wrong_shape_model_output_is_rejected():
    model = FakeSentenceModel(output=np.ones((1, 3)))
    embedder, _ = embedder_for(model)

    with pytest.raises(EmbeddingFailedError):
        embedder.embed_documents(["text"])


def test_model_errors_are_wrapped_without_leaking_text(caplog):
    model = FakeSentenceModel(error=RuntimeError("SECRET-TEXT leaked"))
    embedder, _ = embedder_for(model)

    with (
        caplog.at_level(logging.WARNING),
        pytest.raises(EmbeddingFailedError) as raised,
    ):
        embedder.embed_documents(["text"])

    assert "SECRET-TEXT" not in str(raised.value)
    assert "SECRET-TEXT" not in caplog.text
    assert raised.value.__cause__ is None


def test_invalid_batch_size_is_rejected():
    with pytest.raises(ValueError):
        SentenceTransformerEmbedder(
            CONFIG, batch_size=0, model_factory=lambda name: FakeSentenceModel()
        )


def test_default_configuration_is_bge_small_with_384_dimensions():
    config = EmbeddingModelConfig()

    assert config.model_name == "BAAI/bge-small-en-v1.5"
    assert config.dimension == 384
