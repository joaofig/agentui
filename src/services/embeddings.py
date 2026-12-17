import os
from collections.abc import Sequence

from beartype import beartype
from loguru import logger
from openai import AsyncOpenAI, OpenAI

DEFAULT_EMBED_MODEL = (
    os.getenv("AGENT_EMBED_MODEL")
    or os.getenv("EMBEDDING_MODEL")
    or "qwen3-embedding-8b"
)
DEFAULT_EMBED_DIM = int(
    os.getenv("AGENT_EMBED_DIM") or os.getenv("EMBEDDING_DIM") or "1536"
)


@beartype
def get_openai_client() -> OpenAI:
    """Instantiate OpenAI client using environment variables."""
    api_key = os.getenv("OPENAI_API_KEY", "")
    base_url = os.getenv("OPENAI_API_URL") or None
    return OpenAI(api_key=api_key, base_url=base_url)


def get_async_openai_client() -> AsyncOpenAI:
    """Instantiate OpenAI client using environment variables."""
    api_key = os.getenv("OPENAI_API_KEY", "")
    base_url = os.getenv("OPENAI_API_URL") or None
    return AsyncOpenAI(api_key=api_key, base_url=base_url)


@beartype
def embed_texts(
    texts: Sequence[str],
    model: str = DEFAULT_EMBED_MODEL,
    dimensions: int = DEFAULT_EMBED_DIM,
    max_sequence_length: int = 2048,
) -> list[list[float]]:
    """Compute embeddings for a sequence of texts.

    Args:
        texts: List of text strings to embed.
        model: Embedding model name.
        dimensions: Target embedding dimension (for models supporting Matryoshka
            embeddings).
        max_sequence_length: Maximum sequence length for text inputs.

    Returns:
        List of embedding vectors.
    """
    if not texts:
        return []

    client = get_openai_client()
    num_chunks = len(texts) // max_sequence_length + 1
    text_list = list(texts)
    responses = []
    for i in range(num_chunks):
        chunk = text_list[i * max_sequence_length : (i + 1) * max_sequence_length]
        try:
            # First attempt with explicit dimensions
            response = client.embeddings.create(
                input=chunk,
                model=model,
                dimensions=dimensions,
            )
        except Exception as e:  # noqa: BLE001 - fallback for any API error
            # Fallback without explicit dimensions if model doesn't support the
            # dimensions parameter.
            logger.error(e)
            response = client.embeddings.create(
                input=chunk,
                model=model,
            )
        responses.extend(response.data)

    ordered = sorted(responses, key=lambda item: item.index)
    return [item.embedding for item in ordered]


@beartype
async def embed_texts_async(
    texts: Sequence[str],
    model: str = DEFAULT_EMBED_MODEL,
    dimensions: int = DEFAULT_EMBED_DIM,
    max_sequence_length: int = 512,
) -> list[list[float | int]]:
    """Compute embeddings for a sequence of texts.

    Args:
        texts: List of text strings to embed.
        model: Embedding model name.
        dimensions: Target embedding dimension (for models supporting Matryoshka
            embeddings).
        max_sequence_length: Maximum sequence length for text inputs.

    Returns:
        List of embedding vectors.
    """
    if not texts:
        return []

    client = get_async_openai_client()
    num_chunks = len(texts) // max_sequence_length + 1
    text_list = list(texts)
    responses = []
    logger.info(f"Model: {model}, {dimensions}")
    for i in range(num_chunks):
        chunk = text_list[i * max_sequence_length : (i + 1) * max_sequence_length]
        try:
            logger.info(f"Processing chunk {i + 1} of {num_chunks}")
            # First attempt with explicit dimensions
            response = await client.embeddings.create(
                input=chunk,
                model=model,
                dimensions=dimensions,
            )
        except Exception as e:  # noqa: BLE001 - fallback for any API error
            # Fallback without explicit dimensions if model doesn't support the
            # dimensions' parameter.
            logger.error(e)
            response = await client.embeddings.create(
                input=chunk,
                model=model,
            )
        responses.extend(response.data)

    ordered = sorted(responses, key=lambda item: item.index)
    return [item.embedding for item in ordered]


@beartype
def embed_query(
    query: str, model: str = DEFAULT_EMBED_MODEL, dimensions: int = DEFAULT_EMBED_DIM
) -> list[float]:
    """Compute embedding for a single query text."""
    embeddings = embed_texts([query], model=model, dimensions=dimensions)
    return embeddings[0] if embeddings else []
