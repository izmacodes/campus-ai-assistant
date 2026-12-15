import os
from dotenv import load_dotenv

load_dotenv()

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
A2A_SPECIALIST_URL = os.getenv("A2A_SPECIALIST_URL", "http://127.0.0.1:8001/a2a/tasks/send")
CHROMA_PERSIST_DIR = os.getenv("CHROMA_PERSIST_DIR", "./data/chroma_db")
DOCS_DIR = os.getenv("DOCS_DIR", "./docs")
TICKETS_LOG_PATH = os.getenv("TICKETS_LOG_PATH", "./data/tickets_log.json")
# Inbox that is told about every enquiry, whoever asked it. Leave empty to turn off.
NOTIFY_EMAIL = os.getenv("NOTIFY_EMAIL", "").strip()
