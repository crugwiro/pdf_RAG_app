"""Load PDFs, split them into chunks, and turn text into embeddings (vectors)."""
from dotenv import load_dotenv
from llama_index.core.node_parser import SentenceSplitter
from llama_index.readers.file import PDFReader
from openai import OpenAI

load_dotenv()  # puts OPENAI_API_KEY from .env into the environment

client = OpenAI()

EMBED_MODEL = "text-embedding-3-large"
EMBED_DIM = 3072  # must match QdrantStorage(dim=...) in vector_db.py
EMBED_BATCH_SIZE = 100  # texts sent per embeddings request

splitter = SentenceSplitter(chunk_size=1000, chunk_overlap=200)


def load_and_chunk_pdf(path: str) -> list[str]:
    """Read a PDF and return its text split into overlapping chunks."""
    docs = PDFReader().load_data(file=path)  # one Document per page
    texts = [d.text for d in docs if getattr(d, "text", None)]
    chunks: list[str] = []
    for t in texts:
        chunks.extend(splitter.split_text(t))
    return chunks


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Return one embedding vector per input text, in the same order."""
    vectors: list[list[float]] = []
    for i in range(0, len(texts), EMBED_BATCH_SIZE):
        batch = texts[i : i + EMBED_BATCH_SIZE]
        response = client.embeddings.create(model=EMBED_MODEL, input=batch)
        vectors.extend(item.embedding for item in response.data)
    return vectors
