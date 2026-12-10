"""Lazy, local-only Sentence Transformers embeddings with verified dimensions."""

from functools import lru_cache

from app.config import Settings


class EmbeddingModelError(RuntimeError):
    """The configured local embedding model could not be loaded or verified."""


@lru_cache(maxsize=4)
def _load_model(model_name: str):
    try:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(model_name)
    except Exception as error:
        raise EmbeddingModelError("The local sentence embedding model is unavailable.") from error
    return model


def embed_text(text: str, settings: Settings) -> list[float]:
    """Embed one document locally and reject unexpected model dimensions."""
    if not text.strip():
        raise ValueError("Embedding input cannot be empty.")
    try:
        model = _load_model(settings.embedding_model)
        dimension = model.get_embedding_dimension()
        if dimension != settings.embedding_dimension:
            raise EmbeddingModelError(
                f"Configured embedding dimension {settings.embedding_dimension} does not "
                f"match model dimension {dimension}."
            )
        vector = model.encode(text, normalize_embeddings=True, convert_to_numpy=True)
        if len(vector) != dimension:
            raise EmbeddingModelError("The embedding output had an unexpected dimension.")
        return [float(value) for value in vector]
    except EmbeddingModelError:
        raise
    except Exception as error:
        raise EmbeddingModelError("Local text embedding failed.") from error
