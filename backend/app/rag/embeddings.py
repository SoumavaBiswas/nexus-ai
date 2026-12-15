"""Embedding function factory supporting local ONNX embeddings or LiteLLM embeddings."""

from __future__ import annotations

import hashlib
import logging
import math
from typing import Any

from chromadb.api.types import Documents, EmbeddingFunction, Embeddings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.core.config import Settings

logger = logging.getLogger(__name__)


class HashingFallbackEmbeddingFunction(EmbeddingFunction[Documents]):
    """Deterministic bag-of-n-grams embedding function for offline/test environments.

    Used only when explicitly injected in tests or if local ONNX model download fails
    in an air-gapped environment.
    """

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim

    @staticmethod
    def name() -> str:
        return "nexus_hashing_fallback"

    def get_config(self) -> dict[str, Any]:
        return {"dim": self.dim}

    @classmethod
    def build_from_config(cls, config: dict[str, Any]) -> HashingFallbackEmbeddingFunction:
        return cls(dim=int(config.get("dim", 256)))

    def __call__(self, input: Documents) -> Embeddings:
        vectors: list[list[float]] = []
        for text in input:
            vec = [0.0] * self.dim
            tokens = [t.strip(".,!?;:()[]{}\"'").lower() for t in text.split() if t.strip()]
            for token in tokens:
                digest = hashlib.sha256(token.encode("utf-8")).digest()
                idx = int.from_bytes(digest[:4], "big") % self.dim
                sign = 1.0 if digest[4] % 2 == 0 else -1.0
                vec[idx] += sign
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors


class LiteLLMEmbeddingFunction(EmbeddingFunction[Documents]):
    """OpenAI-compatible embedding function routed through LiteLLM Proxy."""

    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        from langchain_openai import OpenAIEmbeddings

        self._base_url = base_url
        self._model = model
        self._embeddings = OpenAIEmbeddings(
            model=model,
            base_url=base_url,
            api_key=api_key,
        )

    @staticmethod
    def name() -> str:
        return "nexus_litellm_embeddings"

    def get_config(self) -> dict[str, Any]:
        return {"model": self._model}

    def __call__(self, input: Documents) -> Embeddings:
        return self._embeddings.embed_documents(list(input))


def build_embedding_function(settings: Settings) -> Any:
    """Create the configured ChromaDB-compatible embedding function."""
    if settings.embedding_provider == "litellm":
        return LiteLLMEmbeddingFunction(
            base_url=settings.litellm_base_url,
            api_key=settings.litellm_virtual_key,
            model=settings.embedding_model,
        )
    try:
        return DefaultEmbeddingFunction()
    except Exception as exc:
        logger.warning(
            "Default ONNX embedding function unavailable (%s); falling back to local hashing embeddings.",
            type(exc).__name__,
        )
        return HashingFallbackEmbeddingFunction()
