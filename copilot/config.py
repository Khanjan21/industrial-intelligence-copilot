"""Runtime configuration. Override with environment variables if needed."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# The customer this installation serves (one deployment per customer, data never shared between customers).
COMPANY_NAME = os.getenv("COPILOT_COMPANY", "XYZ Pharma Ltd.")
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "copilot.db"
DOCS_DIR = DATA_DIR / "documents"
INDEX_DIR = DATA_DIR / "index"

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
LLM_MODEL = os.getenv("COPILOT_LLM", "qwen3:4b")
EMBED_MODEL = os.getenv("COPILOT_EMBED", "nomic-embed-text")

# nomic-embed-text expects task prefixes
EMBED_DOC_PREFIX = "search_document: "
EMBED_QUERY_PREFIX = "search_query: "

# 4096 keeps ~72% of Qwen3-4B on a 4 GB GPU (~19 tok/s) with OLLAMA_FLASH_ATTENTION=1 and
# OLLAMA_KV_CACHE_TYPE=q8_0; 8192 drops to ~55% GPU (~12 tok/s). Keep LLM prompts compact.
LLM_NUM_CTX = int(os.getenv("COPILOT_NUM_CTX", "4096"))
LLM_TIMEOUT_S = int(os.getenv("COPILOT_LLM_TIMEOUT", "300"))
