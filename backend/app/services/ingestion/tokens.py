from pathlib import Path
from typing import Protocol

from tokenizers import Tokenizer


class TokenCounter(Protocol):
    """Counts tokens the way the embedding model's tokenizer does."""

    @property
    def special_token_count(self) -> int:
        """Tokens the model adds around every sequence (for example [CLS])."""
        ...

    def count(self, text: str) -> int:
        """Return the number of content tokens, excluding special tokens."""
        ...


class HuggingFaceTokenCounter:
    """Token counting with the tokenizer published with the embedding model.

    Only the lightweight ``tokenizers`` library is used, so no model weights
    or PyTorch are loaded. Truncation and padding are switched off so that
    long texts are counted in full rather than silently capped at the model
    limit.
    """

    def __init__(self, tokenizer: Tokenizer) -> None:
        tokenizer.no_truncation()
        tokenizer.no_padding()
        self._tokenizer = tokenizer
        with_special = tokenizer.encode("a", add_special_tokens=True)
        without_special = tokenizer.encode("a", add_special_tokens=False)
        self._special_token_count = len(with_special.ids) - len(
            without_special.ids
        )

    @classmethod
    def from_pretrained(cls, model_name: str) -> HuggingFaceTokenCounter:
        """Load the tokenizer from a model name or a local model directory."""

        local_file = Path(model_name) / "tokenizer.json"
        if local_file.is_file():
            return cls(Tokenizer.from_file(str(local_file)))
        return cls(Tokenizer.from_pretrained(model_name))

    @property
    def special_token_count(self) -> int:
        return self._special_token_count

    def count(self, text: str) -> int:
        return len(self._tokenizer.encode(text, add_special_tokens=False).ids)
