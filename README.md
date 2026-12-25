# RAG PDF Assistant

Ask questions about your own PDFs and get answers grounded in their content, with the source files cited.

Upload a PDF and the app splits it into chunks, embeds each chunk (turns it into a vector of numbers that captures its meaning), and stores the vectors in **Qdrant**. When you ask a question, the app finds the most relevant chunks and gives them to an **OpenAI chat model**, which answers from that context only.

> New to RAG? Read [`docs/DESIGN.md`](docs/DESIGN.md). It explains every term (ingest, chunk, embed, upsert, Pydantic…), shows how the parts fit together, and lists each design decision.

## Stack

| Part | Tool |
|---|---|
| Answers (LLM) | OpenAI `gpt-4o-mini` |
| Embeddings | OpenAI `text-embedding-3-large` (3072-dim) |
| Vector database | Qdrant (Docker) |
| PDF loading + chunking | LlamaIndex |
| Workflow / retries | Inngest |
| API server | FastAPI + Uvicorn |
| UI | Streamlit |
| Python / packages | Python 3.12, uv |

## Status

| Piece | Status |
|---|---|
| Qdrant container + `vector_db.py` (`QdrantStorage`) | ✅ done |
| `data_loader.py` | ✅ done |
| `custom_types.py` | ✅ done |
| Ingest function (`main.py`, `rag/ingest_pdf`) | ✅ done |
| Query function (`main.py`, `rag/query_pdf_ai`) | ✅ done |
| Streamlit UI (`streamlit_app.py`) | ✅ done |

## Setup

Requirements: Docker, Node.js (for the Inngest dev server), [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

Create `.env` in the project root (it is git-ignored — never commit it):

```
OPENAI_API_KEY=sk-...
```

Start the vector database (first time):

```bash
docker run -d --name qdrantRagDb -p 6333:6333 -p 6334:6334 \
  -v "$(pwd)/qdrant_storage:/qdrant/storage" qdrant/qdrant
```

After that, just `docker start qdrantRagDb`.

## Run

Four terminals:

```bash
docker start qdrantRagDb                                          # Qdrant      :6333
uv run uvicorn main:app --reload                                  # FastAPI     :8000
npx inngest-cli@latest dev -u http://127.0.0.1:8000/api/inngest   # Inngest     :8288
uv run streamlit run streamlit_app.py                             # UI          :8501
```

| URL | What |
|---|---|
| http://localhost:8501 | The app |
| http://localhost:8288 | Inngest dashboard — every ingest/query run, step by step |
| http://localhost:6333/dashboard | Qdrant dashboard — stored points |

## Project layout

```
main.py            FastAPI app + Inngest functions (ingest, query)
vector_db.py       QdrantStorage: upsert() and search()
data_loader.py     load_and_chunk_pdf(), embed_texts()
custom_types.py    Pydantic models for step results
streamlit_app.py   Web UI
docs/DESIGN.md     Design doc: concepts, diagrams, decisions
qdrant_storage/    Qdrant data (git-ignored)
```
