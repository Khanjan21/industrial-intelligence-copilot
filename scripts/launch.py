"""One-click launcher: makes sure everything the app needs is ready, then starts it.

Steps (each is skipped when already done):
  1. Ollama installed?  -> start the Ollama server if it is not running (with the 4 GB-GPU memory settings)
  2. AI models present? -> pull qwen3:4b and nomic-embed-text (one-time download, needs internet)
  3. Reranker present?  -> download ms-marco-MiniLM-L-12-v2 into data/models (one-time)
  4. Data present?      -> generate the databases, PDFs and search index if missing
  5. Start the Streamlit app and open it in the browser

Run:  python -m scripts.launch          (start.bat / start.sh do this for you)
      python -m scripts.launch --check  (prepare everything but do not start the app)
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
MODELS = ["qwen3:4b", "nomic-embed-text"]
OLLAMA_ENV = {"OLLAMA_FLASH_ATTENTION": "1", "OLLAMA_KV_CACHE_TYPE": "q8_0"}


def say(msg: str):
    print(f"[copilot] {msg}", flush=True)


def find_ollama() -> str | None:
    exe = shutil.which("ollama")
    if exe:
        return exe
    for cand in (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
                 Path("/usr/local/bin/ollama"), Path("/opt/homebrew/bin/ollama")):
        if cand.exists():
            return str(cand)
    return None


def ollama_up() -> tuple[bool, list[str]]:
    from copilot import llm
    return llm.is_available()


def ensure_ollama() -> bool:
    ok, _ = ollama_up()
    if ok:
        say("Ollama is running.")
        return True
    exe = find_ollama()
    if not exe:
        say("Ollama is not installed. Install it once with:  winget install Ollama.Ollama   (or https://ollama.com)")
        say("The app will still start, but AI answers are disabled until Ollama runs.")
        return False
    say("Starting Ollama...")
    env = {**os.environ, **OLLAMA_ENV}
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    subprocess.Popen([exe, "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=flags, start_new_session=os.name != "nt")
    for _ in range(30):
        time.sleep(1)
        if ollama_up()[0]:
            say("Ollama started.")
            return True
    say("Ollama did not start in 30 s - start the Ollama app manually, then run this again.")
    return False


def ensure_models():
    _, have = ollama_up()
    exe = find_ollama()
    for m in MODELS:
        if any(h.startswith(m) for h in have):
            say(f"Model {m}: ready.")
            continue
        say(f"Downloading model {m} (one-time, needs internet)...")
        subprocess.run([exe, "pull", m], check=False)


def ensure_reranker():
    from copilot.retrieval import rerank
    say("Reranker: ready." if rerank.available() else
        "Reranker could not be loaded (no internet?) - search falls back to hybrid order.")


def ensure_data():
    from copilot import config as cfg
    if cfg.DB_PATH.exists() and (cfg.DATA_DIR / "medicines.db").exists() and (cfg.INDEX_DIR / "docs.json").exists():
        say("Data: ready (databases, documents and search index found).")
        return
    say("Data missing - generating databases and documents...")
    subprocess.run([sys.executable, "-m", "data_generation.build_dataset"], cwd=ROOT, check=True)
    say("Building the search index...")
    subprocess.run([sys.executable, "-m", "copilot.indexing.build_index"], cwd=ROOT, check=True)


def main():
    os.chdir(ROOT)
    running = ensure_ollama()
    if running:
        ensure_models()
    ensure_reranker()
    if running:
        ensure_data()
    if "--check" in sys.argv:
        say("Everything is ready. Start the app with:  start.bat   (or python -m scripts.launch)")
        return
    say("Starting the app - it opens in your browser at http://localhost:8501 (press Ctrl+C here to stop).")
    subprocess.run([sys.executable, "-m", "streamlit", "run", "app/streamlit_app.py", "--server.headless", "false"],
                   cwd=ROOT)


if __name__ == "__main__":
    main()
