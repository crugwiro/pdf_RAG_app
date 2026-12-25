"""Web UI: upload PDFs and ask questions about them.

Streamlit doesn't call the RAG code directly. It sends Inngest events (the same
ones the dashboard sends) and then polls the Inngest dev server for the result.
"""
import os
import time
from pathlib import Path

import inngest
import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

INNGEST_API = os.getenv("INNGEST_API_BASE", "http://127.0.0.1:8288/v1")
UPLOAD_DIR = Path("uploads")

st.set_page_config(page_title="RAG PDF Assistant", page_icon="📄")


@st.cache_resource
def get_inngest_client() -> inngest.Inngest:
    return inngest.Inngest(app_id="rag_app", is_production=False)


def send_event(name: str, data: dict) -> str:
    """Send an event to Inngest and return its event id."""
    ids = get_inngest_client().send_sync(inngest.Event(name=name, data=data))
    return ids[0]


def wait_for_output(event_id: str, timeout_s: float = 120.0) -> dict:
    """Poll the Inngest dev server until the run started by this event finishes."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        resp = requests.get(f"{INNGEST_API}/events/{event_id}/runs", timeout=5)
        resp.raise_for_status()
        runs = resp.json().get("data", [])
        if runs:
            run = runs[0]
            status = run.get("status")
            if status == "Completed":
                return run.get("output") or {}
            if status in ("Failed", "Cancelled"):
                raise RuntimeError(f"Inngest run {status.lower()}. Open http://localhost:8288 for details.")
        time.sleep(1)
    raise TimeoutError("Timed out waiting for the result. Is the FastAPI server running?")


st.title("📄 RAG PDF Assistant")
st.caption("Upload PDFs, then ask questions. Answers come only from your documents.")

# ---- 1. Ingest ----
st.header("1. Add a PDF")
uploaded = st.file_uploader("Choose a PDF", type=["pdf"])
if uploaded is not None and st.button("Ingest PDF", type="primary"):
    UPLOAD_DIR.mkdir(exist_ok=True)
    path = UPLOAD_DIR / uploaded.name
    path.write_bytes(uploaded.getbuffer())
    with st.spinner(f"Chunking and embedding {uploaded.name}..."):
        try:
            event_id = send_event("rag/ingest_pdf", {"pdf_path": str(path.resolve()), "source_id": uploaded.name})
            out = wait_for_output(event_id)
            st.success(f"Stored {out.get('ingested', 0)} chunks from {uploaded.name}.")
        except Exception as e:
            st.error(f"Ingest failed: {e}")

# ---- 2. Ask ----
st.header("2. Ask a question")
with st.form("ask"):
    question = st.text_input("Question")
    top_k = st.slider("Chunks to retrieve (top_k)", 1, 10, 5)
    asked = st.form_submit_button("Ask")

if asked and question.strip():
    with st.spinner("Searching and generating an answer..."):
        try:
            event_id = send_event("rag/query_pdf_ai", {"question": question.strip(), "top_k": top_k})
            out = wait_for_output(event_id)
            st.subheader("Answer")
            st.write(out.get("answer", ""))
            sources = out.get("sources", [])
            st.caption(f"Sources: {', '.join(sources) or 'none'} · chunks used: {out.get('num_contexts', 0)}")
        except Exception as e:
            st.error(f"Query failed: {e}")
