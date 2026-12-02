# Industrial Intelligence Copilot: Project Documentation

**Maintenance & quality intelligence assistant for regulated manufacturing.** Runs fully offline on a laptop.

Prepared for the AmpleLogic technical assessment. The demo customer is **XYZ Pharma Ltd.**, a fictitious pharmaceutical manufacturer with 2 plants and 8 machines.

---

## 1. Business problem

When a machine misbehaves in a pharmaceutical or other regulated plant, the engineer has to rebuild the history before acting. Typical questions:
- When was it last maintained, and what was done?
- Which parts were replaced?
- Has this happened before? What was the cause, and did the fix work?
- Which procedure applies?
- Were product batches affected, and are there complaints?

The answers sit in separate places:

| Information | Typical system |
|---|---|
| Maintenance records, schedules, parts | CMMS / maintenance logs |
| Breakdowns, incidents, corrective actions (CAPA) | Incident / QMS records |
| Sensor readings | Historian / SCADA |
| Product complaints, batch records | QMS / MES |
| Manuals, SOPs, work instructions | Document management (PDF) |

Investigations are therefore **slow** (hours of manual searching) and **incomplete**, because links across systems are easy to miss. For example, a lubrication task was skipped before a bearing failure, and the batches packed during the fault later produced sealing complaints. Investigations are also **inconsistent**, depending on who does them.

Generic AI chatbots are not an answer either. In a GMP environment an assistant must **never invent** dates, records, procedures or root causes. Many companies also cannot send manufacturing data to cloud AI services.

**Goal:** an assistant that brings all of this evidence together in seconds, explains it in plain language with its sources, and leaves every decision to qualified people. It must run on the customer's own hardware.

## 2. Solution overview

A chat application with **two assistants**:

| Assistant | What it answers |
|---|---|
| **🏭 Plant Copilot** | Machine history and maintenance, overdue tasks, sensor trends, breakdowns and similar past incidents, corrective actions and whether they worked, quality complaints, cross-domain patterns, plant-wide comparison, production output/OEE, manuals and SOPs, **investigations** and **Word/PDF investigation reports** |
| **💊 Medicines Inquiry** | Medicine catalogue, packs produced against target, batches, expiry and QC status. Free-form questions are answered with read-only SQL |

Example: an engineer types *"Sachet Packing Machine 4 is overheating, vibrating and sealing is incorrect, please investigate."* The copilot replies in plain language with:
- **What is happening now:** "normally ~49 °C, now ~59 °C (10 °C hotter); vibration 2.7× normal (alert zone per SOP-MNT-005); calibration 111 days overdue; rejects 3.9% vs 0.8%".
- **Possible reasons, with the evidence for each:** "this bearing failed 7 times in 2 years; last time it was replaced, but the problem came back".
- **How to check and fix it:** step by step, each step referencing the approved procedure.
- **A clear statement** that the root cause must be confirmed by an engineer.
- **A 14-section, source-tagged report** with a sign-off block.

## 3. Solution architecture

```
                       Streamlit web UI (localhost)  -  two assistants, chat history, data import
                                         │
                      ┌──────────────────┴───────────────────┐
                      ▼                                       ▼
              Plant Copilot agent                     Medicines Inquiry agent
   1. shortcuts (record ids, "generate report")     ready-made SQL tools + guarded
   2. LLM picks ONE tool (JSON schema)              read-only "custom SQL" for unusual
   3. keyword fallback · unknown machine refused    questions (SQL shown to the user)
   4. greetings/off-topic -> fact-free reply
                      │
        ┌─────────────┼──────────────────────────────┬───────────────────────────┐
        ▼             ▼                              ▼                           ▼
   SQL services   Hybrid search                Document Q&A                 Investigation
   (maintenance,  BM25 + vectors (RRF)         retrieve -> de-duplicate ->  rule-based investigation
   production,    over incidents and           rerank -> LLM answer ->      areas from evidence +
   sensors, plant complaints                   citation & number            verified summary +
   overview...)                                verification                 Word/PDF report
        │             │                              │                           │
        ▼             ▼                              ▼                           ▼
   SQLite: copilot.db (18 tables)  ·  medicines.db  ·  vector index (numpy)  ·  25 PDFs + uploads
                                         │
                     Ollama (local): Qwen3-4B (GPU)  ·  nomic-embed-text (CPU)  ·  MiniLM reranker (CPU)
```

### Key design decision: the AI understands, the database answers

A small local model is good at understanding a question, but it cannot be trusted to state facts or do arithmetic. The system therefore separates the two jobs:

| Job | Done by |
|---|---|
| Understand the question and pick the tool | **LLM** (JSON-schema output, about 2 s) |
| Dates, IDs, statuses, counts, totals, OEE, tables | **SQL**: deterministic and traceable to records |
| Find similar incidents and complaints | **Hybrid search** with a transparent score (similarity + shared symptoms + same/sister machine) and the reasons shown |
| Possible causes in an investigation | **Rules over evidence.** An area appears only if records support it (similar incidents, recurrence, skipped PM, overdue tasks, sensor trend) |
| Plain-language text (procedures, summaries) | **LLM, then verified** |

### Trust layer (what stops the AI from inventing things)
- **Facts and tables come only from SQL.** Every reference shown resolves to a real record (tested for every machine).
- **Procedure answers** may only use the retrieved sections. Lines without a valid citation are removed, and **any number not present in the cited text is removed**. Questions the documents don't cover get "not found".
- **Investigation summaries** may not cite unknown record IDs, and sentences claiming the cause of the current problem are removed. Historical root causes are labelled as history, and patterns as "not proof".
- **Conversational replies** (greetings, off-topic) are rejected if they contain any number, record ID or reasoning text.
- **Unknown machines** (e.g. "PKG-999") are refused, never swapped for another machine.
- **AI-written SQL** (Medicines Inquiry) runs on a read-only connection with a SELECT-only authorizer and a 5 s limit, and is shown to the user.
- **Human control:** reports are drafts; every line carries a source tag; edits are logged; approval requires three named reviewers. Imports are validated, previewed and audit-logged.

### Data
- **The data is synthetic but internally consistent.** Over 3 years there are about 210 incidents, 470 corrective actions, 490 work orders, 5,000 daily sensor readings, 19,700 production shift records, 2,400 batches, 230 complaints and 25 controlled PDF documents.
- **A realistic fault runs through every domain.** Sachet Packing Machine 4 is developing a bearing and lubrication problem, visible in its sensors, maintenance gaps, production rejects, complaints and medicine target shortfalls.
- **New data can be added in the app:** CSV imports (sensors, production, incidents, complaints, medicine production, batches) and document uploads (PDF/Word/text). These are validated, chunked and indexed automatically.

## 4. Technology stack

| Layer | Technology | Why |
|---|---|---|
| Language | Python 3.12 | Data and AI ecosystem |
| User interface | Streamlit (+ Altair charts) | Fast, local web UI; chat components |
| Local LLM | **Qwen3-4B** (Q4) via **Ollama** | Best instruction-following and JSON output that fits a 4 GB GPU; about 19 tokens/s on an RTX 2050 |
| Embeddings | **nomic-embed-text** (Ollama, CPU) | Strong retrieval quality; CPU keeps the GPU free for the LLM |
| Reranker | **ms-marco-MiniLM-L-12-v2** (ONNX via fastembed, CPU) | Measured gain on document search (Hit@3 83% → 94%); no PyTorch needed |
| Keyword search | rank-bm25 | Exact IDs, part numbers, SOP numbers |
| Vector store | NumPy arrays + JSON | About 800 items, so brute-force search takes milliseconds; no extra service to install |
| Databases | SQLite (`copilot.db`, `medicines.db`, `chat_history.db`) | Zero-install, file-based, offline |
| Documents | pdfplumber (parsing, tables as rows), python-docx, reportlab (PDF generation and export) | Section-aware chunking with page references |
| Testing | pytest: **167 tests** | Trust rules, numbers vs SQL, routing, imports, history |

## 5. Execution instructions

**Prerequisites:**
- **Python 3.12** and **Ollama** installed (`winget install Ollama.Ollama`).
- Windows 10/11; macOS/Linux also work with `start.sh`.
- An NVIDIA GPU with 4 GB is recommended; CPU-only works, just slower. About 4 GB of free disk.
- Internet is needed **only on the first run**, for the packages and model downloads.

**One-click start:**

```powershell
git clone https://github.com/Khanjan21/industrial-intelligence-copilot.git
cd industrial-intelligence-copilot
start.bat
```

`start.bat` (via `scripts/launch.py`) prepares everything automatically, skipping each step that is already done:
1. Python environment and packages.
2. Starts Ollama, with the memory settings for small GPUs.
3. Downloads `qwen3:4b`, `nomic-embed-text` and the reranker.
4. Checks the data (included in the repository).
5. Starts the Streamlit app in the browser at http://localhost:8501.

Later runs start in a few seconds, fully offline.

**Other useful commands:**
- `python -m pytest`: runs the 167 automated trust tests.
- `python -m scripts.eval_reranker`: reproduces the search-quality measurement.
- `python -m data_generation.build_dataset`, then `python -m copilot.indexing.build_index`: regenerates the synthetic plant data and the search index.
- **Demo:** README section 6 has a 6-minute demo script. Start with *"Which machine needs attention today?"*, investigate Sachet Packing Machine 4, then generate the report.

**Why it isn't cloud-hosted:** it's built to run on the customer's own hardware. Hosted platforms such as Streamlit Community Cloud provide no GPU and about 1 GB of RAM, which is not enough for the local models. Cloud hosting would also break the "GMP data never leaves the plant" requirement.

## 6. Limitations

- **Small model:** a 4B model can produce incomplete procedure answers or occasionally pick the wrong tool. Everything it states is verified, and a "how this was answered" panel shows the tool and records used, but quality is below that of large cloud models.
- **Speed (hardware-bound):** record and production questions take 2–4 s; procedure answers and investigations take 20–40 s on a 4 GB laptop GPU.
- **Synthetic data:** the data is realistic and consistent but generated. It has not been tested on a real plant's records.
- **Question coverage:** production and date questions follow common phrasings. Very unusual wording may fall back to a default period or be refused.
- **Not validated for GxP use:** there is no user authentication, no electronic signatures (21 CFR Part 11) and no formal computer-system validation yet. It is a decision-support prototype.
- **Imports are manual:** CSV and file uploads stand in for live connectors. Uploaded scanned PDFs need OCR, which is not included.
- **Single-user / single-site scale:** SQLite and an in-memory vector index suit one installation per customer, not a multi-tenant cloud service.

## 7. Potential improvements

1. **Connectors** to real systems: CMMS (e.g. SAP PM, Maximo), QMS/DMS (e.g. AmpleLogic), MES and historians. These would bring in data on a schedule, replacing the CSV import.
2. **Compliance:** user login and roles, electronic signatures for report approval, full audit trail, and computer-system validation (GAMP 5).
3. **Larger model on a local GPU server** (still on-premise) for richer language and faster answers, with the same trust layer. Stream verified answers to cut waiting time.
4. **OCR** for scanned documents, plus document version control (supersede / effective dates).
5. **Predictive maintenance:** use sensor trends that preceded past failures to warn before breakdowns (the data already shows vibration rising before 6 of 6 past vibration incidents).
6. **Feedback loop:** let engineers confirm or correct suggested causes, and use the confirmed outcomes to improve the ranking of investigation areas.
7. **Scale-out:** PostgreSQL + pgvector and containerised deployment for multi-site customers.
