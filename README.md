# Industrial Intelligence Copilot

A chat assistant for **maintenance, quality and production** teams that **runs fully offline on a laptop**.

Ask it things like:
- *How many medicine packs did we make yesterday?*
- *When was Sachet Packing Machine 4 last maintained?*
- *Has this problem happened before, and what fixed it?*
- *How do I operate the blister machine?*

Every number and table comes straight from the plant database. Every procedure comes from the controlled manuals and SOPs, with its source. Describe a machine problem and it builds an **investigation overview**, then a **Word/PDF report** for human review. It never invents data, and it never decides a root cause.

📄 **Project documentation** (business problem, architecture, technology stack, execution, limitations, improvements): [DOCUMENTATION.md](DOCUMENTATION.md) (also available as [DOCUMENTATION.docx](DOCUMENTATION.docx)).

### Deployment model (B2B)

```
Software vendor  ──deploys──▶  Customer: XYZ Pharma Ltd. (fictitious pharma manufacturer)
                                ├─ Hyderabad plant:  Blister Packing, Cartoning, Tablet Press, Capsule Filling, Air Compressor
                                └─ Visakhapatnam plant: Sachet Packing Machines 1, 2, 4
```

- **One installation per customer.** It runs on the customer's own hardware, with only that customer's records and documents. Data is never shared between customers.
- **Fully offline**, which suits pharma companies that can't send GMP data outside their network.
- **The customer name is a single setting:** `COMPANY_NAME` in `copilot/config.py`. It flows into the database, the document headers, the chat and the reports.

---

## 1. What you see

The sidebar has **two assistants**:

| Section | For | Data |
|---|---|---|
| **🏭 Plant Copilot** | Machines, maintenance, sensors, incidents, quality complaints, corrective actions, manuals/SOPs, investigations and reports, machine-level production | `data/copilot.db` + 25 PDF documents |
| **💊 Medicines Inquiry** | The medicines we make: catalogue, packs produced vs target, batches, expiry, QC status, plus any other question about this data | Its own database, `data/medicines.db` |

In both:
- **Recommended questions** are shown as soon as the page opens. Click one, or type your own.
- **Answers are in plain language.** Tables and charts come directly from the records. Procedures show numbered sources such as *"[1] Manual for Blister Packing Machine 1 – Section 5.2 Starting the machine (page 2)"*.
- **Suggested follow-up questions** appear after every answer, so the conversation keeps going.
- **Report downloads** (Word, PDF, Markdown) appear inside the Plant Copilot chat.
- **💬 Saved chat history (30 days):** every conversation is saved automatically in `data/chat_history.db` (plain JSON), including tables, charts and report files. Past chats are listed in the sidebar, where you can reopen or delete them. Conversations not touched for 30 days are deleted automatically.
- **💬 Natural conversation:** greetings, "thanks" and "what can you do?" get a short, friendly reply, and off-topic questions get a polite decline. These replies are checked so they can never contain plant facts.
- **⬆️ Import new data (CSV):** a sidebar panel in each assistant.
  - **Plant:** sensor readings, production shift records, incidents and quality complaints. **Medicines:** daily production vs target and batches.
  - **Steps:** download the CSV template, upload, preview the valid and rejected rows (each rejection has a reason, e.g. unknown machine, bad date, negative number), then import.
  - **Automatic fill-in:** incidents and complaints get the next ID, symptoms are recognised from the text, and a complaint's machine is filled in from its batch.
  - **Search updates live:** new incidents and complaints are added to the search index straight away.
  - **No duplicates:** re-importing the same key updates the row.
  - **Audit trail:** every import is written to an `import_log` table (who, when, file, rows).
  - **"Data as of" moves forward** when the imported data is newer.
- **📄 Upload a document** (Plant Copilot): **PDF, Word (.docx), .txt or .md**.
  - It's split into sections automatically, using numbered headings or Word heading styles. PDFs without headings are split per page, and tables are kept as rows.
  - The sections are embedded and added to the document search, so procedure answers cite them immediately.
  - Scanned PDFs without text are rejected ("needs OCR").
  - Uploaded documents can be deleted, which removes them from the search too.
  - In production, imports and uploads would be fed automatically by connectors to the historian, CMMS, MES and DMS.
- **Compact layout:** small, ChatGPT-like text. Suggestion buttons wrap, so the full question is visible.

### Medicines Inquiry (separate assistant and database)

`data/medicines.db` holds four main tables:
- **medicines:** 10 medicines (brand, generic name, strength, form, pack, category, Rx/OTC, storage, shelf life)
- **daily_production:** packs produced per medicine per day, with the **target** and achievement
- **monthly_plan:** monthly targets
- **batches:** batch number, manufacturing and expiry dates, yield, QC status, release date

It is built from the plant's production and batch records, so "yesterday" matches across both assistants.

- **Window:** it keeps a **rolling 30-day window** (`WINDOW_DAYS` in `data_generation/build_medicines.py`). Questions about older dates get a clear "only the last 30 days" message that points to the Plant Copilot, which keeps the full history.
- **Answers:** they explain the result in words (counts, which medicines, what expires first, what was rejected). Tables are available underneath with one click.
- **Dates:** `01-12-2026`, `01/12/2026`, `2026-12-01`, `1 Dec`, `yesterday` and `last week` are all understood.

**Why the medicines data isn't in the vector index:** `medicines.db` is a normal SQLite database. Questions about medicines are about numbers (how many, totals, targets, dates), and SQL answers those exactly. Vector search finds text with a *similar meaning*; it can't add, count or filter by date. The vector index (`data/index/*.npy` + `*.json`) is only used for free text in the Plant Copilot: manual and SOP sections, incident descriptions and complaint texts.

| You ask | How it's answered |
|---|---|
| "What all types of medicines do we produce?" / "Which need a prescription?" | Catalogue tool |
| "How many packs did we produce yesterday and what was the target?" | ✅/❌ per medicine, shortfall, total vs target (SQL) |
| "Which medicine missed its target the most this month?" / "Which category produced most in November?" | Ranking (SQL) |
| "Show daily production vs target of ORS Kids for the last 14 days" | Daily table and chart |
| "Which batches were rejected last month?" / "…expire in the next 6 months?" | Batch tool |
| Anything else, e.g. "average yield per medicine in 2026" | The local AI writes a **read-only SQL query**. It runs on a read-only connection (only SELECT allowed, 5 s limit), and the **SQL is shown with the answer** |

Production totals and targets always go to the ready-made SQL tools, never to AI-written SQL.

## 2. How it works

```
  You type a question
        │
        ▼
  Router: the local LLM (Qwen3-4B) picks ONE tool          ← it never answers by itself
        │  (shortcuts for record ids / "generate report"; keyword fallback; unknown machine → refused;
        │   greetings / off-topic → short conversational reply that may not contain any facts)
        ▼
  Tool runs against the data                               ← answers come only from here
   ├─ SQLite records      → tables: production, maintenance, schedule, parts, sensors, incidents, complaints, actions
   ├─ Search index        → similar incidents / complaints, with the reason each one matched
   ├─ Manuals & SOPs      → plain-language answer written only from cited sections, then verified
   └─ Investigation       → evidence-ranked investigation areas + verified summary → Word/PDF report
```

**Why it's built this way:** a small local model is good at *understanding* a question, but it can't be trusted to *state* facts or do arithmetic. So:

- **Production numbers:** the question is turned into a small query (period, metric, grouping, machine, product, comparison, target), and **SQL computes every number**. Different units (sachets, blister strips, tablets…) are never added together.
- **Procedure answers:** every line must cite a section, and every number must appear in that section, or the line is removed.
- **Investigation summary:** every record ID must exist in the evidence, and statements claiming a cause for the current problem are removed.

## 3. What you can ask

| Topic | Example | You get |
|---|---|---|
| **Production** | "How many medicine packs did we produce yesterday?" | Totals per unit, packs = sachets + blister strips |
| | "Did we pack more than 70000 sachets yesterday?" | ✅ Yes / ❌ No, with the difference |
| | "Compare the output of all machines last week" | One line per machine, a bar chart and a table |
| | "Show the daily output of Sachet Packing Machine 4 for the last 14 days" | Daily trend chart, plus the incidents and maintenance that explain any dips |
| | "Which machine had the most downtime last month?" | Ranking with the answer stated |
| | "What was the OEE of the tablet press last month?" | OEE = availability × performance × quality |
| | "How much did we produce this week compared to last week?" | Change against the same weekdays last week |
| **Maintenance** | "When was Sachet Packing Machine 4 last maintained?" | Date, tasks done and **not done**, parts, technician notes |
| | "What maintenance is overdue in the plant?" | Overdue tasks across all machines |
| | "Show the sensor readings of Sachet Packing Machine 4" | Vibration and temperature against documented limits, with charts |
| **Investigate** | "Sachet Packing Machine 4 is overheating, vibrating… please investigate" | Summary, ranked investigation areas with evidence and procedures, similar incidents, complaints, limitations |
| | "What did we do to fix bearing problems, and did it work?" | Past actions, whether they worked, recurrence within 90 days |
| | "Generate the investigation report" | 14-section, source-tagged report as Word, PDF or Markdown |
| **Manuals & SOPs** | "How do I operate Blister Packing Machine 1?" | Before start / starting / while running / stopping / when to stop, in simple steps with sources |
| | "How should a bearing be inspected?" | Steps from SOP-MNT-004, with limits checked against the source |
| | "How do I upgrade the PLC firmware?" | "Not found in the available documents" |
| **Plant-wide** | "Which machine needs attention today?" / "Which machine has the most breakdowns?" | All machines compared: vibration zone, temperature, overdue PM, open incidents, rejects |
| **Conversation** | "Hello" / "What can you do?" | A short, friendly reply with suggestions |
| Off-topic | "Tell me a joke" / "Capital of France?" | A polite "I can only help with XYZ Pharma Ltd.'s plant…" |
| Trust check | "When was PKG-999 last maintained?" | "There is no machine PKG-999…" (never another machine's data) |

Follow-up questions work ("show *its* sensor readings"). Machines can be named in everyday words: "packing machine 4", "pkg 204", "the tablet press", "the compressor".

### Search quality: de-duplication and a reranker (measured)

Document search works in three steps:
1. **Hybrid search** (keywords + vectors) retrieves 15 candidate sections.
2. **De-duplication:** identical generic sections from different machine manuals (e.g. "Safety Instructions") are kept only once.
3. **Cross-encoder reranker** (`ms-marco-MiniLM-L-12-v2`, 129 MB, ONNX on the CPU): reads each candidate *together with the question* and re-orders them.

Measured on 18 document questions with known correct sections (`python -m scripts.eval_reranker`):

| Setup | Hit@1 | Hit@3 | MRR | Extra time |
|---|---|---|---|---|
| Hybrid search only | 61% | 83% | 0.71 | – |
| + de-duplication | 61% | 83% | 0.74 | – |
| **+ de-duplication + reranker (used)** | **67%** | **94%** | **0.78** | about 1.5 s |

Two other rerankers were tested and rejected: MiniLM-L6 gave no gain, and jina-turbo made results worse. The model is stored in `data/models` and loads offline. If it's missing, search falls back to the hybrid order.

## 4. Model choice (offline, 4 GB GPU)

| Role | Model | Why |
|---|---|---|
| Understanding and writing | **Qwen3-4B** (Q4, 2.5 GB) via Ollama | Best quality that fits a 4 GB GPU. JSON-schema output for reliable tool choice (about 2 s) |
| Search embeddings | **nomic-embed-text** (274 MB) on CPU | Keeps the GPU free for the LLM, so models don't swap |
| Reranker | **ms-marco-MiniLM-L-12-v2** (129 MB) on CPU via fastembed | +11 points Hit@3 on document search, about 1.5 s |

Settings: context window 4096, `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`. That gives about 19 tokens/s on an RTX 2050 laptop.

Typical response times:
- record and production questions: 2–4 s
- procedure answers: 10–30 s
- investigation: about 20 s

## 5. Setup and run

### Quick start (Windows, recommended)

```powershell
git clone https://github.com/Khanjan21/industrial-intelligence-copilot.git
cd industrial-intelligence-copilot
start.bat
```

**`start.bat` does everything automatically**, and skips each step that is already done:
1. Creates the Python environment and installs the packages.
2. Starts **Ollama** if it isn't running, with the memory settings for small GPUs.
3. Downloads the AI models (`qwen3:4b`, `nomic-embed-text`) and the reranker if they're missing.
4. Checks the data. The databases, 25 PDFs and search index are **included in the repository**, so this is normally skipped.
5. Starts the app and **opens it in your browser** at http://localhost:8501.

The first run needs internet and takes about 10–15 minutes, mostly the 3 GB model download. After that, **everything runs offline** and `start.bat` starts the app in a few seconds. On macOS/Linux, use `./start.sh`.

**Before the first run, install these two things:**
- **Python 3.12** from https://www.python.org/downloads/ (tick "Add to PATH")
- **Ollama**: `winget install Ollama.Ollama`, or https://ollama.com

**Hardware:** an NVIDIA GPU with 4 GB is recommended; CPU-only works, just slower. You need about 4 GB of free disk.

### Manual setup (same result, step by step)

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

To **regenerate the data from scratch**, for example with today's date, run `python -m data_generation.build_dataset` and then `python -m copilot.indexing.build_index`.

The dataset is a snapshot with a fixed **"data as of"** date, stored in the database and shown in the sidebar. "Yesterday" and "18 days ago" are relative to that date, so the demo behaves the same whenever you run it.

### Why it isn't deployed to Streamlit Cloud

The app is designed to run **on the customer's own hardware**, and this is deliberate:
- Hosted platforms like Streamlit Community Cloud give about 1 GB of RAM and no GPU, so the local LLM, embeddings and reranker can't run there.
- A public cloud demo would also contradict the core requirement that GMP data never leaves the plant.
- To evaluate the app, clone the repository and run `start.bat`.

## 6. Demo script (about 6 minutes)

1. **Open the app (🏭 Plant Copilot).** Recommended questions are shown. Click **"Show the sensor readings of Sachet Packing Machine 4"**: vibration is in the alert zone and the temperature is rising.
2. Click the **investigate** question. You get the summary, ranked areas (bearing, calibration, lubrication, sealing jaws, product impact) with evidence and procedures.
3. **"Show the daily output and rejects of Sachet Packing Machine 4 for the last 14 days"** Output falls and rejects jump from about 1% to about 5%. The same problem now shows up in the production data.
4. **"What did we do to fix bearing problems…, and did it work?"** Bearing replacement was **not effective**; it recurred every time.
5. **"How do I operate Blister Packing Machine 1?"** Simple steps with numbered sources. Then try **"How do I upgrade the PLC firmware?"** and get "not found".
6. **"How many medicine packs did we produce yesterday?"** Then **"Compare the output of all machines last week"**.
7. **"Generate the investigation report"** Download the Word or PDF draft, with source-tagged lines and a sign-off table.
8. Turn on **"Show how each answer was produced"** in the sidebar to show the tool and the records behind any answer.
9. Switch to **💊 Medicines Inquiry**:
   - Ask **"How many packs did we produce yesterday and what was the target?"** ORS Kids is at about 80% of target, because Sachet Packing Machine 4 has the fault, so the story connects.
   - Ask **"Which medicines need a prescription?"**
   - Ask a free question such as **"What is the average yield per medicine in 2026?"** to show the AI-written, read-only SQL.

## 7. Trust and safety

| Requirement in the brief | How it's enforced | Tested in |
|---|---|---|
| Never invent dates, activities, incidents or complaints | Facts and tables only from SQL. Every shown reference must resolve to a real record | `test_records_trust.py`, `test_chat.py` |
| Correct production numbers | Deterministic parsing, SQL aggregation, units never mixed. Results checked against direct SQL | `test_production.py`, `test_medicines.py` |
| Custom questions can't change data | Read-only connection, SELECT-only authorizer, 5 s limit, SQL shown to the user | `test_medicines.py` |
| Never invent procedures | Citation and number verifier. Out-of-scope questions are refused | `test_verifiers.py`, `test_llm_grounding.py` |
| No unsupported causation | Causal-claim filter. Patterns labelled "not proof". Past root causes labelled as history | `test_verifiers.py` |
| Identify missing information | ⚠️ Missing items, honest "no data" / "not found" messages, limitations section | several |
| LLM never answers by itself | Router only picks tools. Conversational replies are rejected if they contain any number, record ID or reasoning text. Unknown machines are refused | `test_chat.py` |
| Imports are safe and traceable | Validation with reasons, preview before saving, upsert instead of duplicates, `import_log` audit trail | `test_importer.py` |
| Human control and traceability | Report is a draft. Every line has a source tag. Approval requires three named reviewers | `test_investigation_report.py` |

## 8. Data

The synthetic plant has 8 machines and 3 years of history:
- **production:** about 19,700 shift records (output, rejects, downtime, OEE inputs)
- **maintenance:** about 210 incidents and 490 work orders
- **sensors and quality:** about 5,000 sensor readings and 230 complaints
- **documents:** 25 PDF manuals, SOPs and work instructions, including machine-specific operating instructions

All domains are consistent with each other. Incident days lose production time, defect-related incidents raise rejects, and the developing fault on Sachet Packing Machine 4 shows in its sensors, output and complaints. See [data/DATASET.md](data/DATASET.md).

## 9. Limitations and next steps

- **Answer quality.** A 4B model is sometimes incomplete or picks the wrong tool. Everything it says is verified, and the "how it was answered" panel makes the tool choice visible.
- **Production questions.** They follow common phrasings (periods, metrics, groupings). Unusual questions fall back to a 7-day summary.
- **Next steps:**
  - Connect real systems: CMMS, QMS, MES/production, sensor historian.
  - Add user login and e-signatures for approvals (21 CFR Part 11).
  - Add a larger model on a server for richer language.

## 10. Project structure

```
app/streamlit_app.py     entry point: sidebar with the two assistants
app/views/                plant_chat.py (Plant Copilot) and medicines_chat.py (Medicines Inquiry)
DOCUMENTATION.md / .docx  problem, architecture, tech stack, execution, limitations, improvements
copilot/chat/            agent.py (routing) + tools.py (19 tools -> tables / answers / reports / conversation)
copilot/chat_history.py  saved conversations (30-day retention)
copilot/importer.py      CSV import: validate, preview, save, audit log
copilot/medicines.py     Medicines Inquiry: catalogue, production vs target, batches, read-only custom SQL
copilot/services/        production, machine, incident, complaint, cross_domain, doc_qa, investigation, report
copilot/retrieval/       hybrid search (keywords + vectors) + cross-encoder reranker
scripts/eval_reranker.py before/after measurement of the reranker
scripts/launch.py        one-click launcher used by start.bat / start.sh
start.bat / start.sh     one-click start: environment, Ollama, models, data, app
copilot/indexing/        PDF/Word/text chunking (tables kept as rows), full index build, live index updates
data_generation/         synthetic plant, production records, PDF manuals/SOPs (incl. operating instructions)
data/                    copilot.db, medicines.db, csv/, documents/, index/, reports/
tests/                   167 trust tests
```
