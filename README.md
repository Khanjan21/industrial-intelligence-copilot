# 🏭 Industrial Intelligence Copilot

**An offline AI assistant that helps plant engineers find out *why* a machine is failing in seconds instead of hours, without inventing a single fact.**

Ask it in plain English. It pulls the answer from maintenance records, sensors, incidents, complaints, production data and SOPs, explains it in simple words with sources, and can draft a full investigation report for human sign-off. It runs **100% on a laptop**: no internet, no cloud, no data leaving the plant.

Built for the AmpleLogic technical assessment · Demo customer: **XYZ Pharma Ltd.** (fictitious pharma manufacturer, 2 plants, 8 machines)

📄 Full project documentation (problem, architecture, stack, limitations, roadmap): **[DOCUMENTATION.md](DOCUMENTATION.md)** · [Word version](DOCUMENTATION.docx)

---

## ✨ Highlights

| | |
|---|---|
| 🔍 **Investigates machine problems** | Describe the symptoms. You get what's happening now, possible causes backed by evidence, the fix steps from SOPs, and a 14-section Word/PDF report |
| 🛡️ **Never makes things up** | Facts come only from SQL. Procedure answers are citation- and number-checked. Root causes are never claimed |
| 🔒 **Fully offline** | Local AI (Qwen3-4B via Ollama), SQLite and local search. Built for GMP plants that can't use cloud AI |
| 💬 **Two assistants** | **Plant Copilot** for machines, maintenance, quality and production. **Medicines Inquiry** for packs vs target, batches and expiry |
| 📈 **Measured, not guessed** | 167 automated tests. A reranker raised document-search accuracy (right section in the top 3) from 83% to 94% |
| 🚀 **One-click start** | `git clone` → `.\start.bat`. It sets up everything and opens the browser |

---

## 🚀 Quick start

```powershell
git clone https://github.com/Khanjan21/industrial-intelligence-copilot.git
cd industrial-intelligence-copilot
.\start.bat
```

**That's all.** `.\start.bat` handles everything and skips whatever is already done:
- **Step 1:** creates the Python environment and installs the packages.
- **Step 2:** starts **Ollama**, tuned for small GPUs.
- **Step 3:** downloads the AI models (`qwen3:4b`, `nomic-embed-text`) and the reranker. This is one-time, about 3 GB.
- **Step 4:** checks the data. The databases, 25 PDFs and the search index **ship with the repo**.
- **Step 5:** opens the app at **http://localhost:8501**.

The first run takes about 10–15 minutes and needs internet. After that it **starts in seconds, fully offline**. In Command Prompt, plain `start.bat` also works. On macOS/Linux, use `./start.sh`. Folder paths with spaces are fine.

**Install once beforehand:**
- **Python 3.12** from [python.org](https://www.python.org/downloads/). Tick "Add to PATH".
- **Ollama**: run `winget install Ollama.Ollama`, or get it from [ollama.com](https://ollama.com).

**Hardware:** an NVIDIA GPU with 4 GB is recommended; CPU-only works, just slower. You need about 4 GB of free disk.

<details>
<summary><b>Manual setup (step by step)</b></summary>

```powershell
git clone https://github.com/Khanjan21/industrial-intelligence-copilot.git
cd industrial-intelligence-copilot
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
ollama pull qwen3:4b
ollama pull nomic-embed-text
setx OLLAMA_FLASH_ATTENTION 1
setx OLLAMA_KV_CACHE_TYPE q8_0                            # then restart Ollama
.venv\Scripts\python -m scripts.launch --check            # checks models, reranker and data
.venv\Scripts\streamlit run app/streamlit_app.py          # http://localhost:8501
.venv\Scripts\python -m pytest                            # 167 trust tests (optional)
```

- **Regenerate all data:** run `python -m data_generation.build_dataset`, then `python -m copilot.indexing.build_index`.
- **Fixed "data as of" date:** the dataset is a snapshot with a fixed date, shown in the sidebar. "Yesterday" always means the same day, so the demo behaves the same whenever you run it.

</details>

---

## 🎬 Try it: a 6-minute demo

1. **Plant Copilot opens with recommended questions.** Click **"Show the sensor readings of Sachet Packing Machine 4"**. Vibration is in the alert zone and the temperature is rising.
2. **Click the *investigate* question.** You get a plain-language summary and ranked areas to check: bearing, calibration, lubrication, sealing jaws and product impact, each with evidence and procedures.
3. **Ask "Show the daily output and rejects of Sachet Packing Machine 4 for the last 14 days".** Output drops and rejects jump from about 1% to about 5%. The same fault shows up in production.
4. **Ask "What did we do to fix bearing problems, and did it work?"** The bearing replacement was **not effective**; the problem came back every time.
5. **Ask "How do I operate Blister Packing Machine 1?"** You get simple steps with numbered sources. Then ask **"How do I upgrade the PLC firmware?"** and it honestly answers "not found".
6. **Ask "How many medicine packs did we produce yesterday?"**, then **"Compare the output of all machines last week"**.
7. **Ask "Generate the investigation report".** Download a Word or PDF draft with source-tagged lines and a sign-off table.
8. **Turn on "Show how each answer was produced"** in the sidebar. You see the tool and records behind every answer.
9. **Switch to 💊 Medicines Inquiry:**
   - **"How many packs did we produce yesterday and what was the target?"** ORS Kids is at about 80% of target, because it's made on the faulty Sachet Packing Machine 4. The story connects across both assistants.
   - Then ask **"What is the average yield per medicine in 2026?"** to see the AI write a read-only SQL query.

---

## 💬 What you can ask

### 🏭 Plant Copilot

| Topic | Example | You get |
|---|---|---|
| **Investigate** | "Sachet Packing Machine 4 is overheating, vibrating… please investigate" | Current state, ranked causes with evidence, fix steps, similar incidents, complaints, limitations |
| | "Generate the investigation report" | 14-section, source-tagged Word / PDF / Markdown report |
| | "What did we do to fix bearing problems, and did it work?" | Past actions, whether each worked, recurrence within 90 days |
| **Maintenance** | "When was Sachet Packing Machine 4 last maintained?" | Date, tasks done and **not done**, parts, technician notes |
| | "What maintenance is overdue in the plant?" | Overdue tasks across all machines |
| | "Show the sensor readings of Sachet Packing Machine 4" | Vibration and temperature against documented limits, with charts |
| **Production** | "How many medicine packs did we produce yesterday?" | Totals per unit (packs = sachets + blister strips) |
| | "Did we pack more than 70000 sachets yesterday?" | ✅ Yes / ❌ No, with the difference |
| | "Compare the output of all machines last week" | One line per machine, a bar chart and a table |
| | "Which machine had the most downtime last month?" | Ranking with the answer stated |
| | "What was the OEE of the tablet press last month?" | OEE = availability × performance × quality |
| | "How much did we produce this week compared to last week?" | Change against the same weekdays last week |
| **Manuals & SOPs** | "How do I operate Blister Packing Machine 1?" | Before start / starting / running / stopping, in simple steps with sources |
| | "How should a bearing be inspected?" | Steps from SOP-MNT-004, with limits checked against the source |
| | "How do I upgrade the PLC firmware?" | "Not found in the available documents" |
| **Plant-wide** | "Which machine needs attention today?" | All machines compared: vibration, temperature, overdue PM, open incidents, rejects |
| **Trust check** | "When was PKG-999 last maintained?" | "There is no machine PKG-999…" (never another machine's data) |
| **Small talk** | "Hello" / "What can you do?" / "Tell me a joke" | A friendly reply, or a polite "I can only help with the plant…" |

Follow-ups work, for example "show *its* sensor readings". Machines can be named casually: "packing machine 4", "pkg 204", "the tablet press", "the compressor".

### 💊 Medicines Inquiry

| You ask | How it's answered |
|---|---|
| "What types of medicines do we produce?" / "Which need a prescription?" | Catalogue tool |
| "How many packs did we produce yesterday and what was the target?" | ✅/❌ per medicine, the shortfall, and the total against target (SQL) |
| "Which medicine missed its target the most this month?" | Ranking (SQL) |
| "Show daily production vs target of ORS Kids for the last 14 days" | Daily table and chart |
| "Which batches were rejected last month?" / "…expire in the next 6 months?" | Batch tool |
| Anything else, e.g. "average yield per medicine in 2026" | The AI writes a **read-only SQL query** (only SELECT allowed, 5 s limit), and the **SQL is shown** with the answer |

How it handles data and dates:
- **Own database, last 30 days:** it uses its own database (`data/medicines.db`) and keeps a **rolling 30-day window**. Older dates get a clear message pointing to Plant Copilot, which keeps the full history.
- **Matching numbers:** the data is derived from the plant records, so the numbers match across both assistants.
- **Production totals and targets** always use the ready-made SQL tools, never AI-written SQL.
- **Flexible dates:** `01-12-2026`, `1 Dec`, `yesterday` and `last week` are all understood.

---

## ⚙️ How it works

### The core idea: the AI understands, the database answers

A small local model is great at **understanding** a question but can't be trusted to **state facts** or do arithmetic. So it never answers on its own.

**Once,** a build pipeline creates the knowledge base, which ships with the repo:

```mermaid
flowchart TD
    A["<b>Plant sources (synthetic for the demo)</b><br/>maintenance logs · incidents and CAPA · sensor readings · production shifts · batches · complaints · manuals and SOPs"]:::src
    B["<b>1. Generate plant data</b><br/>3 years, 8 machines, one consistent fault story → copilot.db (18 tables) + medicines.db (data_generation/)"]:::step
    C["<b>2. Generate documents</b><br/>25 controlled PDFs: machine manuals, SOPs, work instructions (reportlab)"]:::step
    D["<b>3. Chunk documents</b><br/>pdfplumber → one chunk per numbered section, tables kept as rows, page references → about 370 sections"]:::step
    E["<b>4. Embed and index</b><br/>nomic-embed-text vectors → .npy + .json for documents, incidents, complaints · keyword index → BM25"]:::step
    F["<b>Knowledge base ready</b><br/>data/copilot.db · data/medicines.db · data/index/ (vectors + metadata)"]:::done
    A --> B --> C --> D --> E --> F
    classDef src fill:#E2EFDA,stroke:#70AD47,color:#1F3864
    classDef step fill:#DEEAF6,stroke:#5B9BD5,color:#1F3864
    classDef done fill:#E2EFDA,stroke:#70AD47,color:#1F3864
```

**Every question** goes through five steps:

```mermaid
flowchart TD
    A["<b>Engineer asks in plain English</b><br/>e.g. Sachet Packing Machine 4 is overheating and vibrating, please investigate"]:::src
    B["<b>1. Understand</b><br/>Qwen3-4B picks ONE of 19 tools (JSON schema, about 2 s) · unknown machine → refused · greetings → friendly, fact-free reply"]:::step
    C["<b>2. Fetch evidence</b><br/>SQL on SQLite: maintenance, sensors, production, incidents · hybrid search: BM25 + vectors merged with RRF · documents: de-duplicate → MiniLM rerank"]:::step
    D["<b>3. Reason over evidence</b><br/>investigation rules: recurrence, skipped PM, overdue tasks, sensor trends · a cause is listed only if records support it"]:::step
    E["<b>4. Explain</b><br/>Qwen3-4B writes plain language from the evidence only"]:::step
    F["<b>5. Verify</b><br/>citations must exist · numbers must appear in the source · root-cause claims removed · unknown record IDs rejected"]:::step
    G["<b>Answer shown</b><br/>plain words + tables and charts + numbered sources · optional 14-section Word/PDF report for sign-off"]:::done
    A --> B --> C --> D --> E --> F --> G
    classDef src fill:#E2EFDA,stroke:#70AD47,color:#1F3864
    classDef step fill:#DEEAF6,stroke:#5B9BD5,color:#1F3864
    classDef done fill:#E2EFDA,stroke:#70AD47,color:#1F3864
```

Three examples of this in practice:
- **Production numbers:** the question becomes a small structured query (period, metric, machine, product, comparison), and **SQL computes every number**. Different units such as sachets and tablets are never added together.
- **Procedure answers:** every line must cite a section, and every number must appear in that section. Otherwise the line is removed.
- **Investigations:** every record ID must exist, and any claim about the *current* problem's root cause is removed. Patterns are labelled "not proof".

### 🛡️ Trust and safety: every rule is tested

| Requirement | How it's enforced | Tested in |
|---|---|---|
| Never invent dates, activities, incidents or complaints | Facts only from SQL; every reference resolves to a real record | `test_records_trust.py`, `test_chat.py` |
| Correct production numbers | Deterministic parsing and SQL aggregation, checked against direct SQL | `test_production.py`, `test_medicines.py` |
| Custom questions can't change data | Read-only connection, SELECT-only authorizer, 5 s limit, SQL shown | `test_medicines.py` |
| Never invent procedures | Citation and number verifier; out-of-scope questions refused | `test_verifiers.py`, `test_llm_grounding.py` |
| No unsupported root causes | Causal-claim filter; patterns marked "not proof"; past causes labelled as history | `test_verifiers.py` |
| Admit missing information | ⚠️ Missing items listed; honest "no data" / "not found" messages | several |
| AI never answers alone | It only picks tools. Small-talk replies containing numbers or record IDs are rejected | `test_chat.py` |
| Safe, traceable imports | Validation with reasons, preview, upsert, `import_log` audit trail | `test_importer.py` |
| Humans decide | Reports are drafts, every line is source-tagged, three named approvers | `test_investigation_report.py` |

### 🔎 Search quality: measured before and after

Document search runs in three steps:
- **Step 1, hybrid search:** keywords + vectors retrieve 15 candidate sections.
- **Step 2, de-duplication:** identical generic sections, such as the same "Safety Instructions" in every manual, are kept once.
- **Step 3, cross-encoder reranker:** `ms-marco-MiniLM-L-12-v2` (129 MB, on the CPU) reads each candidate *together with the question* and re-orders them.

Measured on 18 questions with known correct sections (`python -m scripts.eval_reranker`):

| Setup | Hit@1 | Hit@3 | MRR | Extra time |
|---|---|---|---|---|
| Hybrid search only | 61% | 83% | 0.71 | – |
| + de-duplication | 61% | 83% | 0.74 | – |
| **+ de-duplication + reranker (used)** | **67%** | **94%** | **0.78** | about 1.5 s |

Notes on the reranker:
- **Hit@1 / Hit@3:** the share of questions where the right section was ranked first, or in the top 3.
- **MRR:** an average score for how high the right section is ranked (1.0 = always first).
- **Rejected alternatives:** MiniLM-L6 gave no gain, and jina-turbo made results worse.
- **Offline fallback:** the model loads offline from `data/models`. If it's missing, search falls back to the hybrid order.

---

## 🧰 Built for daily use

- **Answers explained in words,** with tables and charts underneath, numbered sources, and dates in dd-mm-yyyy.
- **Suggested follow-ups** after every answer, and **follow-up memory** ("what about last time?").
- **💬 30-day chat history** for each assistant, including tables, charts and report files. Chats can be reopened or deleted, and old ones are removed automatically.
- **⬆️ CSV import:**
  - **Plant:** sensors, production, incidents and complaints. **Medicines:** daily production and batches.
  - **Workflow:** download the template, upload, preview the valid and rejected rows (each with a reason), then import.
  - **Automatic fill-in:** new IDs are assigned and symptoms are detected automatically.
  - **Live search:** new incidents and complaints are searchable immediately.
  - **Audit trail:** re-imports update rows instead of duplicating them, and every import is logged.
- **📄 Document upload (PDF / Word / .txt / .md):**
  - **Automatic sections:** split by headings, or by page if there are none, with tables kept as rows.
  - **Instant citations:** sections are indexed and cited right away.
  - **Scanned PDFs** are rejected with a "needs OCR" message.
  - **Delete:** removing a document also removes it from search.
- **Compact, ChatGPT-like layout:** small text, and suggestion buttons that show the full question.

---

## 🧠 Models and technology

| Role | Model / tool | Why |
|---|---|---|
| Understanding and writing | **Qwen3-4B** (Q4, 2.5 GB) via Ollama | Best quality that fits a 4 GB GPU. JSON-schema output gives reliable tool choice (about 2 s) |
| Search embeddings | **nomic-embed-text** (274 MB, CPU) | Keeps the GPU free for the AI model, so there's no model swapping |
| Reranker | **ms-marco-MiniLM-L-12-v2** (129 MB, CPU, ONNX) | +11 points on Hit@3, about 1.5 s |
| Keyword search / vectors | rank-bm25 + NumPy | Exact IDs and SOP numbers; about 800 items searched in milliseconds |
| App and storage | Streamlit, Altair, SQLite | Local web app, charts, zero-setup databases |
| Documents | pdfplumber, python-docx, reportlab | Read PDFs and Word files; write Word/PDF reports |

**Settings:** context window 4096, `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`. That gives about 19 tokens/s on an RTX 2050 laptop GPU.

**Typical speed:**
- Record and production questions: 2–4 s.
- Procedure answers: 10–30 s.
- Investigations: about 20 s.

---

## 🏢 Deployment model

```
Software vendor  ──deploys──▶  Customer: XYZ Pharma Ltd.
                                ├─ Hyderabad plant:      Blister Packing, Cartoning, Tablet Press, Capsule Filling, Air Compressor
                                └─ Visakhapatnam plant:  Sachet Packing Machines 1, 2, 4
```

- **One installation per customer.** It runs on the customer's own hardware, with only their records. No data is shared between customers.
- **The customer name is one setting:** `COMPANY_NAME` in `copilot/config.py`. It flows into the data, documents, chat and reports.
- **Why it isn't on Streamlit Cloud:**
  - Free hosting has no GPU and about 1 GB of RAM, which is too little for local AI.
  - A public cloud copy would break the promise that **GMP data never leaves the plant**.

---

## 📊 The data

A synthetic but fully consistent plant: **8 machines, 3 years of history.**
- **Production:** about 19,700 shift records (output, rejects, downtime, OEE inputs).
- **Maintenance:** about 210 incidents, 470 corrective actions and 490 work orders.
- **Sensors and quality:** about 5,000 daily sensor readings, 2,400 batches and 230 complaints.
- **Documents:** 25 PDF manuals, SOPs and work instructions, including operating instructions for every machine.

**One realistic fault runs through everything.** Sachet Packing Machine 4 is developing a bearing and lubrication problem. It shows in its sensors, maintenance gaps, rejects, complaints and missed medicine targets. Details are in [data/DATASET.md](data/DATASET.md).

**Why medicines data isn't in the vector index:**
- Medicine questions are about numbers (how many, totals, targets, dates), and SQL answers those exactly.
- Vector search finds *similar text*; it can't count or filter by date.
- So the vector index covers only free text: SOP sections, incident descriptions and complaint texts.

---

## ⚠️ Limitations and next steps

**Current limitations:**
- **Small model:** a 4B model sometimes gives an incomplete answer or picks the wrong tool. Its claims are always verified, and the "how it was answered" panel shows the tool used.
- **Phrasing coverage:** production questions follow common wording. Unusual phrasing falls back to a 7-day summary.
- **Prototype, not GxP-validated:** there is no login, no e-signatures and no formal validation. The data is synthetic.

**Next steps:**
- Live connectors to CMMS, QMS, MES and historians.
- User roles and 21 CFR Part 11 e-signatures.
- A larger on-premise model.
- Predictive maintenance alerts.

The full lists are in [DOCUMENTATION.md](DOCUMENTATION.md#6-limitations).

---

## 📁 Project structure

```
start.bat / start.sh     one-click start: environment, Ollama, models, data, app
scripts/launch.py        the launcher used by start.bat / start.sh
app/streamlit_app.py     entry point: sidebar with the two assistants
app/views/               plant_chat.py (Plant Copilot) and medicines_chat.py (Medicines Inquiry)
copilot/chat/            agent.py (routing) + tools.py (19 tools -> answers / tables / reports / conversation)
copilot/services/        production, machine, incident, complaint, cross_domain, doc_qa, investigation, report
copilot/retrieval/       hybrid search (keywords + vectors) + cross-encoder reranker
copilot/indexing/        PDF/Word/text chunking, full index build, live index updates
copilot/medicines.py     Medicines Inquiry: catalogue, production vs target, batches, read-only custom SQL
copilot/importer.py      CSV import: validate, preview, save, audit log
copilot/chat_history.py  saved conversations (30-day retention)
data_generation/         synthetic plant, production records, PDF manuals and SOPs
data/                    copilot.db, medicines.db, csv/, documents/, index/
scripts/eval_reranker.py before/after measurement of the reranker
tests/                   167 trust tests
DOCUMENTATION.md / .docx full project documentation
```
