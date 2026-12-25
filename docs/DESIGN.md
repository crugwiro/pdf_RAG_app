# RAG PDF Assistant — Design Doc

> Status: **design approved, code not built yet**. Each "Build step" below is implemented one at a time and reviewed before the next.

## 1. In one paragraph

You upload a PDF. The app splits it into small pieces, turns each piece into a list of numbers that captures its meaning, and stores those numbers in a vector database (Qdrant). Later you ask a question. The app turns the question into numbers the same way, finds the stored pieces whose numbers are closest, and gives those pieces plus your question to an OpenAI chat model (the LLM). The LLM writes an answer **using only those pieces**, and the app shows you which PDF(s) the answer came from.

That pattern is **RAG — Retrieval-Augmented Generation**: *retrieve* relevant text, *augment* the prompt with it, then *generate* an answer.

---

## 2. Vocabulary (read this first)

| Term | Plain meaning | In this app |
|---|---|---|
| **RAG** | Retrieval-Augmented Generation. Look up relevant facts first, then let the LLM answer from them, instead of from memory. | The whole system. |
| **LLM** | Large Language Model — the AI that reads text and writes text. | OpenAI `gpt-4o-mini`. |
| **Ingest** | "Take in." The full process of getting a document *into* the system so it can be searched later: load → chunk → embed → store. | The `rag/ingest_pdf` Inngest function. |
| **Load / parse** | Read the raw file and pull out its text. | `PDFReader` from LlamaIndex. |
| **Chunk** | A small piece of a document (here 1000 **tokens** ≈ 750 words ≈ 4000 characters; a token is a word-piece, the unit models read). We split documents because (1) search is more precise on small pieces and (2) we only send the few relevant pieces to the LLM, not the whole PDF. | `SentenceSplitter(chunk_size=1000, chunk_overlap=200)`. |
| **Chunk overlap** | Neighbouring chunks share some text (here 200 tokens) so a sentence cut at a boundary still appears whole in one chunk. | `chunk_overlap=200`. |
| **Embedding** | A list of numbers (a **vector**) that represents the *meaning* of a text. Texts with similar meaning get vectors that point in similar directions. "car repair" and "fixing an automobile" end up close; "banana bread" ends up far away. | OpenAI `text-embedding-3-large`. |
| **Embed** (verb) | Run text through an embedding model to get its vector. | `embed_texts([...])`. |
| **Vector / dimension** | The vector is the list of numbers; its *dimension* is how many numbers. Every vector in one collection must have the same dimension. | 3072 numbers per vector. |
| **Embedding model** | A model trained only to make embeddings. It does **not** write answers; a separate chat model does that. | `text-embedding-3-large`. |
| **Vector database** | A database built to store vectors and quickly find the ones closest to a given vector. | Qdrant, in Docker. |
| **Collection** | Qdrant's word for a table. | `docs`. |
| **Point** | One row in a collection: an **id** + a **vector** + a **payload**. One chunk = one point. | |
| **Payload** | Extra data saved next to a vector — here the chunk's original text and which file it came from. The vector is for *finding*; the payload is what you *get back*. | `{"text": "...", "source": "report.pdf"}` |
| **Upsert** | **Up**date + in**sert**: "insert this point; if a point with this id already exists, replace it." Makes re-ingesting the same PDF safe — no duplicates. | `QdrantStorage.upsert()`. |
| **Deterministic id** | An id computed from the data itself, so the same input always gives the same id. Needed for upsert to replace instead of duplicate. | `uuid5(NAMESPACE_URL, f"{source}:{chunk_index}")` |
| **Similarity search / retrieval** | Given a query vector, return the stored points whose vectors are closest. | `QdrantStorage.search()`. |
| **Cosine similarity** | The closeness measure: compares the *direction* of two vectors. 1.0 = same meaning, ~0 = unrelated. | `Distance.COSINE`. |
| **top_k** | How many closest chunks to return. | 5 by default. |
| **Context** | The retrieved chunk texts that are pasted into the prompt for the LLM. | `contexts` list. |
| **Source** | Which document a context came from — shown to the user as a citation. | `sources` list. |
| **Prompt / augmentation** | The message sent to the LLM. "Augmented" = it contains the retrieved contexts, not just the question. | Built in the query function. |
| **Grounding / hallucination** | *Grounded* = answer is backed by the given context. *Hallucination* = the model states something not supported. We reduce it by telling Claude to answer only from the context and to say when the answer isn't there. | System prompt rule. |
| **Pydantic** | A Python library for **data models with validation**. You declare a class with typed fields; Pydantic checks incoming data matches (right types, required fields present) and converts it to/from JSON. | `custom_types.py`; Inngest's `PydanticSerializer`. |
| **Serialize** | Turn a Python object into text (JSON) so it can be saved or sent over the network — and back again (*deserialize*). | Inngest stores each step's result as JSON. |
| **FastAPI** | Python web framework: turns Python functions into HTTP endpoints. | `app = FastAPI()` in `main.py`. |
| **Uvicorn** | The server program that actually runs a FastAPI app. | `uv run uvicorn main:app`. |
| **Inngest** | A workflow engine. You send it an **event**; it runs the **function** subscribed to that event, one **step** at a time, retrying failed steps and recording every result. | Runs ingest and query. |
| **Event** | A named message with data, e.g. `rag/ingest_pdf` + `{pdf_path, source_id}`. | Sent by Streamlit. |
| **Step** (`ctx.step.run`) | A checkpoint inside a function. If the function fails later, finished steps aren't re-run — their saved results are reused. | `load-and-chunk`, `embed-and-upsert`, ... |
| **Idempotent** | Safe to run twice with the same result. Upsert + deterministic ids make ingest idempotent, which matters because Inngest may retry. | |
| **Streamlit** | Python library for quick web UIs without HTML/JS. | `streamlit_app.py`. |

---

## 3. Components

```mermaid
flowchart LR
    U([You]) -->|upload PDF / ask question| ST[Streamlit UI<br/>streamlit_app.py]
    ST -->|send event| IDS[Inngest Dev Server<br/>:8288]
    IDS -->|calls function over HTTP<br/>/api/inngest| API[FastAPI + Inngest functions<br/>main.py · :8000]
    API -->|load + chunk| DL[data_loader.py<br/>LlamaIndex]
    API -->|embed text| OAI[(OpenAI<br/>embeddings)]
    API -->|upsert / search| VDB[vector_db.py<br/>QdrantStorage]
    VDB --> QD[(Qdrant<br/>Docker :6333)]
    API -->|context + question| CL[(OpenAI gpt-4o-mini<br/>answers)]
    ST -->|poll run result| IDS
```

| Component | File / where | Job | Status |
|---|---|---|---|
| Streamlit UI | `streamlit_app.py` | Upload PDFs, ask questions, show answer + sources | ✅ Done, tested |
| Inngest Dev Server | `npx inngest-cli dev` | Receives events, calls our functions, retries, dashboard | ✅ Works |
| FastAPI app | `main.py` | Hosts the Inngest functions at `/api/inngest` | ✅ Done |
| Ingest function | `main.py` | load → chunk → embed → upsert | ✅ Done, tested |
| Query function | `main.py` | embed question → search → ask the LLM | ✅ Done, tested |
| Data loader | `data_loader.py` | `load_and_chunk_pdf()`, `embed_texts()` | ✅ Done, tested |
| Vector store | `vector_db.py` | `QdrantStorage.upsert()`, `.search()` | ✅ Done, tested |
| Data models | `custom_types.py` | Pydantic models for step/function results | ✅ Done |
| Qdrant | Docker `qdrantRagDb` | Stores vectors on disk in `./qdrant_storage` | ✅ Running |

---

## 4. Flow 1 — Ingest a PDF

```mermaid
sequenceDiagram
    participant U as You
    participant ST as Streamlit
    participant I as Inngest
    participant F as Ingest function
    participant O as OpenAI embeddings
    participant Q as Qdrant

    U->>ST: upload report.pdf
    ST->>ST: save to uploads/report.pdf
    ST->>I: event rag/ingest_pdf {pdf_path, source_id}
    I->>F: run
    Note over F: step "load-and-chunk"
    F->>F: PDFReader → text → SentenceSplitter → N chunks
    Note over F: step "embed-and-upsert"
    F->>O: embed N chunks
    O-->>F: N vectors (3072 numbers each)
    F->>Q: upsert N points {id=uuid5(source:i), vector, payload{text, source}}
    F-->>I: {ingested: N}
```

What a chunk looks like on its way in:

```
"...Revenue grew 12% in Q3, driven by..."   ← chunk text (≈1000 tokens)
        │ embed
        ▼
[0.012, -0.044, 0.091, ... 3072 numbers]    ← vector
        │ upsert
        ▼
Point { id: "6f1c…", vector: [...], payload: { text: "...Revenue grew 12%...", source: "report.pdf" } }
```

## 5. Flow 2 — Ask a question

```mermaid
sequenceDiagram
    participant U as You
    participant ST as Streamlit
    participant I as Inngest
    participant F as Query function
    participant O as OpenAI embeddings
    participant Q as Qdrant
    participant C as gpt-4o-mini

    U->>ST: "How much did revenue grow in Q3?"
    ST->>I: event rag/query_pdf_ai {question, top_k: 5}
    I->>F: run
    Note over F: step "embed-and-search"
    F->>O: embed question
    O-->>F: 1 vector
    F->>Q: search(vector, top_k=5)
    Q-->>F: {contexts: [5 chunk texts], sources: ["report.pdf"]}
    Note over F: step "llm-answer"
    F->>C: system rules + contexts + question
    C-->>F: "Revenue grew 12% in Q3 (report.pdf)."
    F-->>I: {answer, sources, num_contexts}
    ST->>I: poll run output
    I-->>ST: result
    ST-->>U: answer + sources
```

**Key idea:** the question and the chunks are embedded with the **same model**, so their vectors live in the same "meaning space" and can be compared.

---

## 6. Decisions

| # | Decision | Why | Trade-off / alternative |
|---|---|---|---|
| D1 | **Python 3.12**, managed by **uv** | llama-index needs ≥ 3.9; 3.12 was installed. uv is fast and locks versions in `uv.lock`. | — |
| D2 | **OpenAI `gpt-4o-mini`** writes the answers, via the `openai` SDK | Cheapest model available to your key ($0.15 in / $0.60 out per 1M tokens, ≈ $0.001 per question) and good enough for answering from given context. One provider and one key for embeddings and answers. | Claude API; the rest of the design doesn't change. |
| D3 | **OpenAI `text-embedding-3-large`** for embeddings | Same provider and key as the answers; high-quality embeddings. | Voyage AI (Anthropic's recommended partner) or local FastEmbed (free). Changing model = change vector size + re-ingest. |
| D4 | **Vector size 3072, cosine distance** | 3072 is what `text-embedding-3-large` outputs; cosine is the standard measure for text embeddings. | Must match the embedding model exactly, or Qdrant rejects the insert. |
| D5 | **Qdrant in Docker**, data in `./qdrant_storage` | Free, local, has a dashboard; the volume keeps data when the container is removed. | Qdrant Cloud for deployment. |
| D6 | **One collection `docs`**, payload `{text, source}` | Simple; `source` lets us cite where an answer came from. | Add `page` to payload later for page-level citations. |
| D7 | **Deterministic ids** `uuid5(source:chunk_index)` | Re-ingesting the same file overwrites its points instead of duplicating them (idempotent — safe with Inngest retries). | If a new version of a file has *fewer* chunks, old extra chunks remain; fix later by deleting by `source` first. |
| D8 | **Chunks of 1000 tokens, 200 overlap** (`SentenceSplitter`) | Common starting point: small enough to be specific, big enough to hold a full idea. SentenceSplitter avoids cutting mid-sentence. | Tune after testing on your PDFs. |
| D9 | **top_k = 5** | Enough context for most questions without flooding the prompt. | Raise for broad questions. |
| D10 | **Inngest** orchestrates ingest and query as steps | Retries, step checkpoints, and a dashboard showing each run's input/output — great for learning and debugging. | Plain FastAPI endpoints are simpler but give none of that. |
| D11 | **LLM call inside a normal `step.run`** using the OpenAI SDK | Official SDK, clear code, and the step result is still saved and retried by Inngest. | Inngest's `step.ai.infer` — not used, to keep one way of calling Claude. |
| D12 | **System prompt: answer only from context; say "I don't know" otherwise** | Reduces hallucination; answers stay traceable to sources. | — |
| D14 | **Pydantic models** for step results | Inngest saves step results as JSON; typed models make that safe and self-documenting. | Plain dicts work but are easy to get wrong. |
| D15 | **Streamlit** for the UI | Pure Python; a working upload + chat page in ~60 lines. | A React frontend for production. |
| D16 | **Secrets only in `.env`** (`OPENAI_API_KEY`), `.env` git-ignored | Keys must never be committed or pasted into chats. | — |

---

## 7. Data shapes (Pydantic)

```python
class RAGChunkAndSrc(BaseModel):     # result of "load-and-chunk"
    chunks: list[str]
    source_id: str

class RAGUpsertResult(BaseModel):    # result of "embed-and-upsert"
    ingested: int

class RAGSearchResult(BaseModel):    # result of "embed-and-search"
    contexts: list[str]
    sources: list[str]

class RAGQueryResult(BaseModel):     # final result of the query function
    answer: str
    sources: list[str]
    num_contexts: int
```

## 8. Prompt sent to the LLM

```
system: You answer questions using only the provided context.
        If the context does not contain the answer, say you don't know.
        Cite the source file names you used.

user:   Context:
        - <chunk 1>
        - <chunk 2>
        ...
        Question: <question>
```

---

## 9. Build steps (in order)

1. ✅ **Fix config** — `OPENAI_API_KEY` in `.env`; `.env` and `uploads/` git-ignored; `.env` removed from git staging.
2. ✅ **`data_loader.py`** — `load_and_chunk_pdf(path) -> list[str]`, `embed_texts(texts) -> list[list[float]]`. Tested: 3072-dim vectors.
3. ✅ **`custom_types.py`** — the Pydantic models in §7.
4. ✅ **Ingest function** in `main.py` — event `rag/ingest_pdf`. Tested: 2 chunks stored; re-ingest keeps 2 points (no duplicates).
5. ✅ **Query function** in `main.py` — event `rag/query_pdf_ai`, calls `gpt-4o-mini`. Tested: correct answer with source; says "I don't know" when the PDF lacks the answer.
6. ✅ **`streamlit_app.py`** — upload + ask, polls Inngest for results. Tested with Streamlit's AppTest: answer + sources shown.
7. **End-to-end test** (§11).

## 10. Running it (4 terminals)

```bash
docker start qdrantRagDb                                             # 1. vector DB
uv run uvicorn main:app --reload                                     # 2. API  :8000
npx inngest-cli@latest dev -u http://127.0.0.1:8000/api/inngest      # 3. Inngest :8288
uv run streamlit run streamlit_app.py                                # 4. UI   :8501
```

## 11. How we'll know it works

- Inngest dashboard → send `rag/ingest_pdf` → run succeeds; Qdrant dashboard (`:6333/dashboard`) shows points in `docs`.
- Send `rag/query_pdf_ai` with a question the PDF answers → `answer` is correct and `sources` lists the file.
- Ask something the PDF doesn't cover → the LLM says it doesn't know.
- Re-ingest the same PDF → point count stays the same (upsert, not duplicate).

## 12. Things to remember

1. **Embed questions and documents with the same model.** Different models = incomparable vectors.
2. **Vector size is fixed per collection.** Changing embedding model means a new collection and re-ingesting.
3. **The vector finds; the payload answers.** Always store the original text in the payload.
4. **The LLM never sees the whole PDF** — only the top_k chunks. Bad chunks → bad answers. Chunking is the first thing to tune.
5. **Upsert + deterministic ids = safe retries.**
6. **Inngest steps are checkpoints** — keep each step's result small and JSON-serializable.
7. **Secrets live in `.env` only.**
