import os
import re
from typing import List, Dict
import chromadb
from langchain_ollama import OllamaEmbeddings
from src.config import OLLAMA_BASE_URL, EMBED_MODEL, CHROMA_PERSIST_DIR, DOCS_DIR

COLLECTION_NAME = "campus_policies"


def get_chroma_collection():
    os.makedirs(CHROMA_PERSIST_DIR, exist_ok=True)
    client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
    return client.get_or_create_collection(name=COLLECTION_NAME)


def get_embedder() -> OllamaEmbeddings:
    return OllamaEmbeddings(base_url=OLLAMA_BASE_URL, model=EMBED_MODEL)


def parse_markdown_sections(filepath: str) -> List[Dict]:
    filename = os.path.basename(filepath)
    with open(filepath, "r", encoding="utf-8") as f:
        text = f.read()

    parts = re.split(r"(?=^##\s+)", text, flags=re.MULTILINE)
    chunks: List[Dict] = []
    for idx, part in enumerate(parts):
        part = part.strip()
        if not part:
            continue
        lines = part.splitlines()
        section_title = (
            lines[0].replace("##", "").strip()
            if lines[0].startswith("##")
            else f"Part {idx + 1}"
        )
        body = "\n".join(lines[1:]).strip() if len(lines) > 1 else part
        chunks.append({
            "id": f"{filename}::sec_{idx + 1}",
            "text": f"[{filename} | {section_title}]\n{body}",
            "source": filename,
            "section": section_title,
        })
    return chunks


def index_documents() -> int:
    collection = get_chroma_collection()
    embedder = get_embedder()

    all_chunks: List[Dict] = []
    if os.path.isdir(DOCS_DIR):
        for fname in sorted(os.listdir(DOCS_DIR)):
            if fname.endswith(".md"):
                all_chunks.extend(parse_markdown_sections(os.path.join(DOCS_DIR, fname)))

    if not all_chunks:
        return 0

    texts = [c["text"] for c in all_chunks]
    embeddings = embedder.embed_documents(texts)

    collection.upsert(
        ids=[c["id"] for c in all_chunks],
        documents=texts,
        embeddings=embeddings,
        metadatas=[{"source": c["source"], "section": c["section"]} for c in all_chunks],
    )
    return len(all_chunks)


def retrieve_passages(query: str, k: int = 4) -> List[Dict]:
    collection = get_chroma_collection()
    if collection.count() == 0:
        index_documents()

    embedder = get_embedder()
    q_emb = embedder.embed_query(query)
    results = collection.query(query_embeddings=[q_emb], n_results=k)

    passages: List[Dict] = []
    for doc, meta, dist in zip(
        results["documents"][0],
        results["metadatas"][0],
        results["distances"][0],
    ):
        passages.append({
            "source": meta["source"],
            "section": meta["section"],
            "content": doc,
            "distance": round(float(dist), 4),
        })
    return passages


if __name__ == "__main__":
    n = index_documents()
    print(f"Indexed {n} sections.")
    for item in retrieve_passages("late exam fee penalty"):
        print(f"-> {item['source']} | {item['section']} (dist={item['distance']})")
