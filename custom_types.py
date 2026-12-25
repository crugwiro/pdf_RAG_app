"""Pydantic models for the data passed between Inngest steps.

Inngest saves each step's return value as JSON. These models declare the exact
shape of that data, so Pydantic can validate it and convert it to and from JSON.
"""
from pydantic import BaseModel


class RAGChunkAndSrc(BaseModel):
    """Result of the "load-and-chunk" step."""
    chunks: list[str]
    source_id: str


class RAGUpsertResult(BaseModel):
    """Result of the "embed-and-upsert" step."""
    ingested: int


class RAGSearchResult(BaseModel):
    """Result of the "embed-and-search" step."""
    contexts: list[str]
    sources: list[str]


class RAGQueryResult(BaseModel):
    """Final result of the query function."""
    answer: str
    sources: list[str]
    num_contexts: int
