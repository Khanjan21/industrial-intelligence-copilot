# Industrial Intelligence Copilot

**An offline AI assistant that helps plant engineers find out *why* a machine is failing in seconds instead of hours, without inventing a single fact.**

Built for the AmpleLogic technical assessment · Demo customer: **XYZ Pharma Ltd.** (fictitious; 2 plants, 8 machines) · Runs fully on a laptop, no internet or cloud needed

---

## At a glance

| | |
|---|---|
| **What it is** | A chat app with two assistants: **Plant Copilot** (machines, maintenance, quality, investigations) and **Medicines Inquiry** (production vs target, batches, expiry) |
| **What it does best** | Investigates a failing machine end to end and writes a **source-tagged investigation report** for human sign-off |
| **Why it can be trusted** | Every fact comes from the database or a cited document. AI-written text is checked, and anything unsupported is removed |
| **Where it runs** | 100% on the customer's own hardware: local AI model (Qwen3-4B via Ollama), SQLite and local search |
| **Proof** | 167 automated tests. Document-search accuracy measured and improved from 83% to 94% |
| **How to start** | `git clone` → `start.bat`. One click sets up everything |

---

## 1. The problem

When a machine starts misbehaving in a pharmaceutical plant, the engineer must first rebuild its story:
- When was it last serviced, and what was done?
- Has this happened before? What fixed it, and did the fix hold?
- Which procedure applies?
- Were product batches affected, and have customers complained?

**The answers are scattered across five or more systems.** Maintenance logs, incident and CAPA records, sensor historians, complaint and batch records, and PDF manuals and SOPs all live in different places.

The result:
- **Slow:** hours of manual searching per investigation.
- **Incomplete:** links between systems are easy to miss. For example, a skipped lubrication task led to a bearing failure, which led to sealing complaints weeks later.
- **Inconsistent:** the result depends on who investigates.

A generic AI chatbot doesn't solve this. In a GMP environment an assistant must **never invent** a date, record, procedure or root cause. Most manufacturers also **cannot send production data to the cloud**.

**The goal:** pull all the evidence together in seconds, explain it in plain language with sources, keep humans in charge of every decision, and run entirely inside the plant.

## 2. What I built

### A real conversation, end to end

An engineer types:

*"Sachet Packing Machine 4 is overheating, vibrating and sealing is incorrect, please investigate."*

Within about 30 seconds the copilot answers in plain language:
- **What's happening now:** "Normally about 49 °C, now about 59 °C, which is 10 °C hotter. Vibration is 2.7× normal, which is the alert zone per SOP-MNT-005. Calibration is 111 days overdue. Rejects are 3.9% against a normal 0.8%."
- **Possible reasons, each with evidence:** "This bearing has failed 7 times in 2 years. Last time it was replaced, but the problem came back."
- **How to check and fix it:** step-by-step actions, each linked to the approved procedure.
- **An honest boundary:** "The root cause must be confirmed by an engineer."
- **One click more:** a 14-section Word/PDF investigation report with a source tag on every line and a sign-off block.

### Two assistants, one simple sidebar

| Assistant | Ask it things like |
|---|---|
| **🏭 Plant Copilot** | *"Which machine needs attention today?"* · *"When was Tablet Press 1 last serviced?"* · *"Show the temperature trend for last month"* · *"Have we seen this problem before?"* · *"How do I clean Blister Packing Machine 1?"* · *"What was production output yesterday?"* · *"Investigate…"* → report |
| **💊 Medicines Inquiry** | *"How many packs of Paracetamol did we make against target this week?"* · *"Which batches expire soon?"* · *"Which batches failed QC?"* · plus free-form questions, answered with read-only SQL that is shown to the user |

### Built for daily use, not just a demo
- **Answers explained in words,** with tables and charts available underneath, and dates in dd-mm-yyyy.
- **Follow-up questions remembered.** You can ask "what about last time?" without repeating the machine name.
- **Chat history kept for 30 days,** separately for each assistant.
- **New data added from the app:**
  - CSV import for sensors, production, incidents, complaints, medicine production and batches.
  - PDF/Word/text uploads, which are chunked and indexed automatically.
  - Every import is validated, previewed and audit-logged.
- **Natural small talk.** Greetings get a friendly reply. Unknown machines are refused rather than guessed.

## 3. How it works

### The core idea: the AI understands, the database answers

A small local AI model is good at **understanding** a question but cannot be trusted to **state facts** or do arithmetic. So every question follows the same four steps:
- **Step 1, understand:** the AI reads the question and picks the right tool, for example "maintenance history for machine X". This takes about 2 seconds.
- **Step 2, fetch evidence:** the tool gets the facts from SQL, or searches incidents and documents.
- **Step 3, explain:** the AI turns the evidence into plain language.
- **Step 4, verify:** every citation and number is checked against the source before the user sees it.

| Job | Who does it |
|---|---|
| Understand the question and choose the tool | **AI model** (structured JSON output) |
| Dates, record IDs, counts, totals, OEE, tables | **SQL**: exact and traceable |
| Find similar past incidents and complaints | **Hybrid search**: keywords + meaning, with the match reasons shown |
| Possible causes in an investigation | **Rules over evidence.** A cause is listed only if records support it |
| Readable explanations and procedure answers | **AI model, then verified** |

### Architecture

```
                 Streamlit web app (localhost) - 2 assistants · chat history · data import
                                         │
                 ┌───────────────────────┴────────────────────────┐
                 ▼                                                ▼
         Plant Copilot agent                              Medicines Inquiry agent
   AI picks one of 19 tools (JSON)                ready-made SQL tools + guarded
   unknown machine → refused                      read-only custom SQL (shown to user)
   greetings → friendly, fact-free reply
                 │
     ┌───────────┼────────────────────┬──────────────────────────┐
     ▼           ▼                    ▼                          ▼
 SQL services  Hybrid search        Document Q&A               Investigation
 maintenance,  BM25 + vectors       search → de-duplicate →    evidence-based causes +
 production,   over incidents and   rerank → answer →          verified summary +
 sensors       complaints           verify citations           Word/PDF report
     │           │                    │                          │
     ▼           ▼                    ▼                          ▼
  SQLite: copilot.db (18 tables) · medicines.db · vector index · 25 PDFs + uploads
                                         │
        Ollama (local): Qwen3-4B (GPU) · nomic-embed-text (CPU) · MiniLM reranker (CPU)
```

### The trust layer: how it avoids making things up
- **Facts come only from the database.** Every record ID shown links to a real record, and this is tested for every machine.
- **Procedure answers** may use only the retrieved document sections:
  - Lines without a valid citation are removed.
  - Any number not found in the cited text is removed.
  - Questions the documents don't cover get "not found".
- **Investigations never claim a root cause.** Sentences stating the cause of the current problem are filtered out. Past causes are labelled as history, and patterns as "not proof".
- **Small talk can't leak facts.** Friendly replies containing numbers or record IDs are rejected.
- **No guessing machines.** Asking about "PKG-999" gets a clear refusal, not another machine's data.
- **AI-written SQL is fenced in:** a read-only connection, SELECT statements only, a 5-second limit, and the query is always shown.
- **Humans stay in control:** reports are drafts, every line has a source tag, edits are logged, and approval needs three named reviewers.

### The data behind the demo
- **Synthetic but consistent:** 3 years of history.
  - About 210 incidents, 470 corrective actions and 490 work orders.
  - 5,000 daily sensor readings and 19,700 production shift records.
  - 2,400 batches, 230 complaints and 25 controlled PDF documents.
- **One realistic fault runs through every system.** Sachet Packing Machine 4 is developing a bearing and lubrication problem. It shows up in its sensors, maintenance gaps, production rejects, customer complaints and missed medicine targets, just as it would in a real plant.

## 4. Technology stack

Every component is free, runs offline and fits on a laptop with a 4 GB GPU.

| Layer | Technology | Why this choice |
|---|---|---|
| Language | Python 3.12 | Best data and AI ecosystem |
| Interface | Streamlit + Altair charts | Clean local web app with chat built in |
| AI model | **Qwen3-4B** via **Ollama** | Best instruction-following and JSON output that fits 4 GB of GPU memory. About 19 tokens/s on an RTX 2050 laptop GPU |
| Embeddings | **nomic-embed-text** (CPU) | Strong search quality; runs on the CPU so the GPU stays free for the AI model |
| Reranker | **ms-marco-MiniLM-L-12-v2** (ONNX) | Raised the share of questions with the right document in the top 3 from 83% to 94%. Lightweight, no PyTorch |
| Keyword search | rank-bm25 | Exact matches for IDs, part numbers and SOP numbers |
| Vector store | NumPy + JSON | About 800 items search in milliseconds; nothing extra to install |
| Databases | SQLite | Zero setup, file-based, offline |
| Documents | pdfplumber, python-docx, reportlab | Reads PDFs (including tables) and writes Word/PDF reports |
| Quality | pytest: **167 tests** | Trust rules, numbers vs SQL, routing, imports, history |

## 5. How to run it

**You need:** Python 3.12, Ollama (`winget install Ollama.Ollama`), about 4 GB of free disk, and internet for the first run only. An NVIDIA GPU is recommended; CPU-only works, just slower.

```powershell
git clone https://github.com/Khanjan21/industrial-intelligence-copilot.git
cd industrial-intelligence-copilot
start.bat
```

**That's it.** `start.bat` prepares everything and skips whatever is already done:
- **Step 1:** creates the Python environment and installs the packages.
- **Step 2:** starts Ollama, tuned for small GPUs.
- **Step 3:** downloads the AI models and the reranker. This is one-time, about 3 GB.
- **Step 4:** checks the data, which ships with the repository.
- **Step 5:** opens the app in your browser at http://localhost:8501.

The first run takes about 10–15 minutes. After that it starts in seconds, fully offline. On macOS/Linux, use `./start.sh`. Folder paths with spaces are fine.

**Try this first:**
- Ask *"Which machine needs attention today?"*
- Then *"Investigate Sachet Packing Machine 4."*
- Then click **Generate report**.
- README section 6 has a full 6-minute demo script.

**Useful extras:**
- `python -m pytest` runs the 167 tests.
- `python -m scripts.eval_reranker` reproduces the search measurement.
- `python -m data_generation.build_dataset` followed by `python -m copilot.indexing.build_index` regenerates all the data.

**Why it isn't hosted on Streamlit Cloud:**
- Free hosting has no GPU and about 1 GB of memory, which is not enough for local AI.
- More importantly, a public cloud copy would break the promise that **plant data never leaves the plant**.

## 6. Limitations

- **Small model:** a 4B model sometimes gives an incomplete procedure answer or picks the wrong tool. Its claims are always verified, and a "How this was answered" panel shows the tool and records used. Language quality is still below large cloud models.
- **Speed depends on hardware:** record and production questions take 2–4 s. Procedure answers and investigations take 20–40 s on a 4 GB laptop GPU.
- **Synthetic data:** it is realistic and consistent, but it hasn't been tested on a real plant's records.
- **Phrasing coverage:** production and date questions follow common wording. Very unusual phrasing may fall back to a default period or be politely refused.
- **Not yet GxP-validated:** there is no login, no electronic signatures (21 CFR Part 11) and no formal computer-system validation. It is a decision-support prototype.
- **Manual imports:** CSV and file uploads stand in for live system connectors. Scanned PDFs would need OCR, which is not included.
- **One site per install:** SQLite and an in-memory index suit one installation per customer, not a multi-tenant cloud service.

## 7. What's next

- **Live connectors:** pull data automatically from CMMS (SAP PM, Maximo), QMS/DMS (e.g. AmpleLogic), MES and historians, replacing the CSV imports.
- **Compliance:** user roles, electronic signatures for report approval, a full audit trail and GAMP 5 validation.
- **A bigger on-premise model** on a local GPU server: richer language and faster answers, with the same trust layer. Answers would stream so users don't wait.
- **OCR and document versioning:** read scanned documents and track supersession and effective dates.
- **Predictive maintenance:** warn before a breakdown. In this data, vibration rose before all 6 past vibration incidents.
- **Learning from engineers:** let engineers confirm or correct suggested causes, and use those outcomes to rank causes better.
- **Scale-out:** PostgreSQL + pgvector and containers for multi-site customers.
