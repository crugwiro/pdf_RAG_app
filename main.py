import logging
import os
import uuid

import inngest
import inngest.fast_api
from dotenv import load_dotenv
from fastapi import FastAPI
from openai import OpenAI

from custom_types import RAGChunkAndSrc, RAGQueryResult, RAGSearchResult, RAGUpsertResult
from data_loader import embed_texts, load_and_chunk_pdf
from vector_db import QdrantStorage

load_dotenv()

openai_client = OpenAI()
CHAT_MODEL = "gpt-4o-mini"
SYSTEM_PROMPT = (
    "You answer questions using only the provided context. "
    "If the context does not contain the answer, say you don't know. "
    "Cite the source file names you used."
)

inngest_client = inngest.Inngest(
    app_id="rag_app",
    logger=logging.getLogger("uvicorn"),
    is_production=False,
    serializer=inngest.PydanticSerializer(),
)


@inngest_client.create_function(
    fn_id="RAG: Ingest PDF",
    trigger=inngest.TriggerEvent(event="rag/ingest_pdf"),
)
async def rag_ingest_pdf(ctx: inngest.Context):
    """Event data: {"pdf_path": "...", "source_id": "..." (optional, defaults to the file name)}."""
    pdf_path = ctx.event.data["pdf_path"]
    source_id = ctx.event.data.get("source_id") or os.path.basename(pdf_path)

    # Step 1: read the PDF and split it into chunks.
    async def _load() -> RAGChunkAndSrc:
        return RAGChunkAndSrc(chunks=load_and_chunk_pdf(pdf_path), source_id=source_id)

    # Step 2: embed every chunk and store it in Qdrant.
    async def _upsert(data: RAGChunkAndSrc) -> RAGUpsertResult:
        vectors = embed_texts(data.chunks)
        # Same file + same chunk number -> same id, so re-ingesting replaces instead of duplicating.
        ids = [str(uuid.uuid5(uuid.NAMESPACE_URL, f"{data.source_id}:{i}")) for i in range(len(data.chunks))]
        payloads = [{"text": chunk, "source": data.source_id} for chunk in data.chunks]
        QdrantStorage().upsert(ids, vectors, payloads)
        return RAGUpsertResult(ingested=len(data.chunks))

    chunks_and_src = await ctx.step.run("load-and-chunk", _load, output_type=RAGChunkAndSrc)
    result = await ctx.step.run("embed-and-upsert", _upsert, chunks_and_src, output_type=RAGUpsertResult)
    return result.model_dump()


@inngest_client.create_function(
    fn_id="RAG: Query PDF",
    trigger=inngest.TriggerEvent(event="rag/query_pdf_ai"),
)
async def rag_query_pdf(ctx: inngest.Context):
    """Event data: {"question": "...", "top_k": 5 (optional)}."""
    question = ctx.event.data["question"]
    top_k = int(ctx.event.data.get("top_k", 5))

    # Step 1: embed the question with the same model as the chunks, then find the closest chunks.
    async def _search() -> RAGSearchResult:
        query_vector = embed_texts([question])[0]
        found = QdrantStorage().search(query_vector, top_k)
        return RAGSearchResult(contexts=found["contexts"], sources=found["sources"])

    # Step 2: give the retrieved chunks + the question to the LLM.
    async def _answer(found: RAGSearchResult) -> str:
        context_block = "\n\n".join(f"- {c}" for c in found.contexts)
        user_content = (
            f"Context:\n{context_block}\n\n"
            f"Source files: {', '.join(found.sources) or 'none'}\n\n"
            f"Question: {question}"
        )
        response = openai_client.chat.completions.create(
            model=CHAT_MODEL,
            temperature=0.2,  # low = more factual, less creative
            max_tokens=1024,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
        )
        return (response.choices[0].message.content or "").strip()

    found = await ctx.step.run("embed-and-search", _search, output_type=RAGSearchResult)
    answer = await ctx.step.run("llm-answer", _answer, found)
    return RAGQueryResult(answer=answer, sources=found.sources, num_contexts=len(found.contexts)).model_dump()


app = FastAPI()

inngest.fast_api.serve(app, inngest_client, [rag_ingest_pdf, rag_query_pdf])
