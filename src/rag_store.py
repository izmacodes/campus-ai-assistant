import os
import re
from typing import Dict, List, Tuple
import chromadb
from langchain_ollama import OllamaEmbeddings
from src.config import CHROMA_PERSIST_DIR, DOCS_DIR, EMBED_MODEL, OLLAMA_BASE_URL

COLLECTION_NAME = "campus_policies"
MAX_RELEVANT_DISTANCE = 0.68

NOISE_QUERIES = {
    "yo", "hi", "hie", "hey", "hello", "sup", "ok", "okay", "test",
    "abcd", "abc", "xyz", "asdf", "qwerty", "idk", "na", "none", "hola",
}

TOPIC_KEYWORDS: Dict[str, List[str]] = {
    "hostel_curfew": [
        "hostel", "curfew", "gate", "timing", "timings", "return",
        "biometric", "resident", "residents", "first-year", "senior",
    ],
    "mess_dining": [
        "mess", "dining", "breakfast", "lunch", "dinner",
        "meal", "meals", "rebate", "food",
    ],
    "scholarship": [
        "scholarship", "cgpa", "income", "tuition", "fee support",
        "merit", "means", "50%",
    ],
    "late_fee": [
        "late fee", "penalty", "waiver", "gateway", "deadline",
        "overdue", "fine",
    ],
    "lab_gpu": [
        "gpu", "workstation", "lab", "computing", "safety induction",
        "book", "booking", "3 hours",
    ],
    "internship": [
        "internship", "noc", "offer letter", "advisor", "working days",
    ],
    "attendance": [
        "attendance", "attendacne", "condonation", "minimum",
        "percentage", "absent",
    ],
    "library": [
        "library", "book", "books", "borrow", "overdue", "fine",
    ],
}

TYPO_MAP = {
    "attendacne": "attendance",
    "atendance": "attendance",
    "scholorship": "scholarship",
    "timming": "timing",
    "timmings": "timings",
    "curfiew": "curfew",
}


def normalize_query(query: str) -> str:
    q = (query or "").strip().lower()
    q = re.sub(r"[^a-z0-9\s-]", " ", q)
    tokens = [TYPO_MAP.get(tok, tok) for tok in q.split()]
    return re.sub(r"\s+", " ", " ".join(tokens)).strip()


def is_meaningful_query(query: str) -> Tuple[bool, str]:
    norm = normalize_query(query)
    if not norm or len(norm) < 3:
        return False, "Please enter a clear campus-policy question."
    if norm in NOISE_QUERIES:
        return (
            False,
            f"'{query.strip()}' is not a policy question. Please ask about a specific campus rule or policy.",
        )
    tokens = [t for t in norm.split() if len(t) > 1 or t.isdigit()]
    if not tokens:
        return False, "Please enter a valid campus-policy question."
    if len(tokens) == 1 and len(tokens[0]) <= 4 and tokens[0] not in {"gpu", "lab", "fee", "noc"}:
        return False, f"'{query.strip()}' needs more context to identify a campus policy."
    return True, ""


def _infer_topics(norm_query: str) -> List[str]:
    matched = []
    for topic, kws in TOPIC_KEYWORDS.items():
        if any(kw in norm_query for kw in kws):
            matched.append(topic)
    return matched


def _passage_matches_topics(passage: Dict, topics: List[str], norm_query: str) -> bool:
    haystack = (
        f"{passage.get('source', '')} {passage.get('section', '')} {passage.get('content', '')}"
    ).lower()
    if topics:
        return any(kw in haystack for t in topics for kw in TOPIC_KEYWORDS.get(t, []))
    stop_words = {
        "what", "when", "where", "which", "with", "from", "have", "does",
        "true", "false", "rule", "rules", "policy", "campus", "about",
    }
    q_tokens = [w for w in norm_query.split() if len(w) >= 4 and w not in stop_words]
    return any(w in haystack for w in q_tokens)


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
    valid, _ = is_meaningful_query(query)
    if not valid:
        return []

    norm_q = normalize_query(query)
    topics = _infer_topics(norm_q)

    collection = get_chroma_collection()
    if collection.count() == 0:
        index_documents()
    if collection.count() == 0:
        return []

    embedder = get_embedder()
    q_emb = embedder.embed_query(norm_q)
    results = collection.query(query_embeddings=[q_emb], n_results=min(k, collection.count()))

    raw_passages: List[Dict] = []
    for doc, meta, dist in zip(
        results["documents"][0],
        results["metadatas"][0],
        results["distances"][0],
    ):
        d_val = round(float(dist), 4)
        if d_val > MAX_RELEVANT_DISTANCE:
            continue
        raw_passages.append({
            "source": meta["source"],
            "section": meta["section"],
            "content": doc,
            "distance": d_val,
        })

    filtered = [p for p in raw_passages if _passage_matches_topics(p, topics, norm_q)]
    if topics and not filtered:
        return []
    return filtered[:2] if filtered else raw_passages[:1]
