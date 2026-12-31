# OpsIQ — AI-Powered SAP Support & Troubleshooting Copilot

OpsIQ is a local-first, standalone portfolio MVP designed to help **junior SAP analysts** and **experienced SAP support teams** investigate incidents, retrieve grounded troubleshooting knowledge, separate documented facts from hypotheses, follow read-only diagnostic steps, and generate evidence-backed handoff summaries.

> **Important Scope & Safety Boundaries**
> - **No live SAP integration:** OpsIQ does not connect to any SAP ECC or S/4HANA system.
> - **No transaction execution:** OpsIQ never executes SAP transactions or modifies SAP data/configuration. All recommendations are read-only checks requiring manual human validation.
> - **Not production/enterprise deployment ready:** Single-local-analyst workspace with **no authentication in v1**.
> - **Backend-only API keys:** `GEMINI_API_KEY` is loaded exclusively by the FastAPI backend and is never exposed to the browser or frontend bundle.
> - **Educational sample knowledge base:** Bundled runbooks are originally authored sample material—not official SAP documentation and containing no proprietary SAP content or SAP Note numbers.

---

## Problem Statement & Intended Users

SAP support incidents frequently span multiple modules (for example, an `SD` billing release failing with an `FI` customer-master error, or an `MM` goods receipt blocked by a closed `FI` posting period) and contain dense error codes, T-codes, dump names, or IDoc statuses. Junior analysts risk chasing wrong root causes or executing unsafe changes, while experienced engineers spend repetitive time assembling evidence and escalation notes.

- **Junior SAP analysts (`junior_guided` mode):** Guided explanations of error meanings, why each read-only check matters, explicit fact-vs-hypothesis separation, and escalation checklists.
- **Experienced SAP support engineers (`senior_concise` mode):** Crisp, high-signal diagnostic checklists and ticket-ready resolution summaries grounded in cited sources.

---

## Key Features

- **Enterprise Dashboard (`/`):** Real-time backend, MongoDB, ChromaDB, and Gemini readiness indicators; live incident totals across all 5 statuses (`Open`, `Investigating`, `Escalated`, `Resolved`, `Closed`); **SAP Module Distribution** and **Priority Distribution** charts; knowledge-base document and chunk counts (`5` sample docs / `95` indexed chunks) with **document-level module coverage** chips; recent incidents; and quick actions. Displays only actual backend data (no fabricated metrics or simulated trends, with explicit sampling disclosure if totals exceed `200`).
- **Incident Management (`/incidents`, `/incidents/:id`):** Create, search, filter (status, module, priority), edit metadata/status, delete with confirmation (cascading to conversation messages), and inspect full persisted incident histories. Automatic SAP token extraction captures error codes, T-codes, ABAP dump names, and IDoc statuses on save.
- **AI Investigation Workbench (`/investigate`, `/investigate/:id`):** Light-only, three-column enterprise workspace with investigation list, central conversational thread, and dedicated Evidence & Citations panel (collapsible drawers on mobile/tablet). Supports `Junior Guided` and `Senior Concise` modes, optional explicit module filtering, collapsible response sections (`Confirmed Facts`, `Possible Hypotheses`, `Recommended Investigation Steps`, `Knowledge Gaps`, `Escalation Notes`, `Guardrail Audit`), expandable ticket-ready resolution summaries with one-click copy, deterministic message ordering/deduplication, stale-request protection, and **MongoDB-backed history restoration across navigation and browser refresh** (restoring selected incident, follow-ups, citations, and resolution summaries).
- **SAP Knowledge Base (`/knowledge`):** Upload and ingest PDF, Markdown, TXT, CSV, and JSON documents with validation and SHA-256 duplicate detection; list/filter registered documents; preview indexed ChromaDB chunks; reindex or delete consistently across MongoDB and ChromaDB; and run direct semantic + exact-match SAP search (no LLM call required).
- **Evidence Citations & Grounded Resolution Summaries:** Every factual claim, hypothesis, and read-only step maps strictly to retrieved ChromaDB chunk IDs (`[S1]`, `[S2]`, ...). Generated resolution summaries distinguish confirmed facts from hypothesized root causes and strip invalid citations or unverified SAP Note mentions.

---

## Technology Stack

| Layer | Technology |
| :--- | :--- |
| **Frontend** | React 19, TypeScript, Vite 6, Tailwind CSS v4, Lucide Icons |
| **Backend** | Python 3.12, FastAPI, Pydantic v2, Uvicorn |
| **AI & Orchestration** | Google Gemini API (`gemini-3.5-flash-lite` default via `langchain-google-genai`), LangChain |
| **RAG & Embeddings** | ChromaDB `1.5.9` (local persistent, cosine space), `ONNXMiniLM_L6_V2` (`all-MiniLM-L6-v2`, 384-dim via `onnxruntime` + `tokenizers`), `langchain-text-splitters`, `pypdf` |
| **Database** | MongoDB 9.0 (`pymongo` async client) |
| **Testing & Quality** | `pytest`, `httpx`, Ruff, Vitest, React Testing Library, Playwright |

*Embedding note:* OpsIQ uses ChromaDB's built-in ONNX `all-MiniLM-L6-v2` runtime rather than `sentence-transformers`/PyTorch so 384-dim embeddings run cleanly on Windows without requiring PyTorch or the blocked `regex` DLL.

---

## System Architecture & RAG Workflow

See [docs/architecture.md](docs/architecture.md) for the full component breakdown.

```text
Incident / Follow-up
  -> Deterministic SAP Parsing (error codes, T-codes, dump names, IDoc statuses, module)
  -> Query Composition (prevents unrelated/non-SAP titles from causing semantic bleed)
  -> Knowledge Retrieval (ChromaDB ONNX all-MiniLM-L6-v2 + exact-match boosts + bounded cross-module diversity)
  -> Relevance & Unsupported-Code Gate (RAG_MIN_RELEVANCE_SCORE = 0.48)
       |-- Insufficient evidence -> Deterministic honest refusal (0 Gemini calls)
       v
  -> Intent Safety Guard (read-only boundary, SAP Note requests, excluded OBYC/WE19)
  -> Grounded Gemini Prompt ([S1]..[Sk] retrieved context + Junior/Senior mode)
  -> Post-Generation Validation (citations, unsafe step removal, SAP Note redaction, query-scoped error codes, dump-name filtering, partial-evidence consistency)
  -> MongoDB Persistence (incidents + messages)
```

### Knowledge Ingestion, Parsing, Chunking & Retrieval
- **Loaders & Validation:** Supports `.pdf` (magic-byte `%PDF-` check), `.md`, `.txt`, `.csv` (per-row `module` metadata propagation), and `.json` with extension, MIME-type, UTF-8, and size limits (`MAX_UPLOAD_SIZE_MB=20`). Computes SHA-256 hashes for duplicate rejection (`HTTP 409`).
- **SAP-Aware Parsing (`sap_parser.py`):** Extracts spaced and compact message codes (`M7 021` → `M7021`), verified T-codes (context-guarded `BP`, sentence-scoped exclusion handling for `OBYC`/`WE19`), ABAP runtime dump names (`TIME_OUT`, `DBSQL_SQL_ERROR`, ...), and IDoc statuses (`51`, `53`, `64`, including Markdown formatting).
- **Scenario-Aware, Token-Bounded Chunking (`chunking.py`):** Preserves scenario headings across continuation chunks and enforces the `all-MiniLM-L6-v2` 256-token model limit (all 5 sample runbooks chunk into **95 chunks**, `0 > 256` tokens).
- **Hybrid Scoring & Cross-Module Retrieval (`retriever.py`):** Combines cosine semantic similarity with deterministic exact-match boosts (`ERROR_CODE_BOOST=0.25`, `TCODE_BOOST=0.10`, `TCODE_DEFINITION_BOOST=0.30` strictly for short unrestricted single-T-code definition/display queries, `DUMP_OR_IDOC_BOOST=0.15`). Auto-inferred incident modules classify the incident without acting as hard ChromaDB filters; only an explicit analyst `module_override` restricts retrieval strictly. A bounded `Decimal` cross-module diversity rule (`CROSS_MODULE_DIVERSITY_MAX_GAP=0.15`) swaps only the tail slot (`limit >= 4`) when a multi-identifier unfiltered query fills all top-K slots from one module and an exact-matched chunk from another module sits within `0.15`.

### Gemini Grounding & Safety Guardrails
- **Citation Validation:** Removes any `[S*]` reference not in retrieved chunks and drops ungrounded `documented_facts`.
- **Metadata Accuracy:** `supported_error_codes` is scoped to verified codes relevant to the current investigation (excluding unrelated retrieved header codes and ABAP dump names like `TIME_OUT`, which stay classified under `dump_names`). Full chunk-level identifiers remain preserved on `CitationSource`.
- **Partial-Evidence Consistency:** Queries combining supported and unsupported codes (e.g., `F5 201` + `F5 999`) deterministically remain `LIMITED` with explicit `knowledge_gaps` instead of being misclassified as `SUFFICIENT` or wholly `INSUFFICIENT`.
- **Read-Only Enforcement:** `intent_guard.py` and `guardrails.py` remove mutating or excluded action steps (`OB52` changes, `ME22N`, `FB08` reversals, `WE19` editing, blind `BD87` reprocessing, `OBYC` config) before marking surviving steps `is_read_only=True` and `requires_human_validation=True`.
- **SAP Note Redaction:** Neutralizes any `SAP Note <number>` not present in retrieved source context across summaries, facts, hypotheses, steps, escalation notes, and resolution summaries.
- **Excluded Active Metadata:** `OBYC` (out of current runbook scope) and `WE19` (non-read-only editing/test tool) are excluded from active T-code recommendation metadata when appearing in exclusion statements, while caveat text remains preserved.

---

## Repository Layout

```text
OpsIQ/
├── .env.example
├── .gitignore
├── README.md
├── docs/
│   └── architecture.md
├── backend/
│   ├── requirements.txt             # Core FastAPI & MongoDB dependencies
│   ├── requirements-rag.txt         # ChromaDB, ONNX Runtime, tokenizers, pypdf
│   ├── requirements-ai.txt          # LangChain & Gemini integration
│   ├── requirements-dev.txt         # pytest, httpx, Ruff
│   ├── pyproject.toml
│   ├── .env.example
│   ├── app/
│   │   ├── main.py
│   │   ├── api/v1/                  # health, knowledge, incidents routers
│   │   ├── core/                    # config, exceptions, logging
│   │   ├── db/                      # MongoManager + repositories
│   │   ├── rag/                     # loaders, chunking, embeddings, vector_store,
│   │   │                            # retriever, gemini_client, prompts, guardrails,
│   │   │                            # investigation_chain, benchmark
│   │   ├── schemas/                 # common, knowledge, incident Pydantic models
│   │   ├── services/                # knowledge_service, incident_service, sap_parser, intent_guard
│   │   └── utils/                   # hashing, text normalization
│   ├── data/
│   │   ├── sample_runbooks/         # 5 originally authored educational SAP files
│   │   ├── chroma/                  # Gitignored local ChromaDB persistence
│   │   └── uploads/                 # Gitignored uploaded document copies
│   ├── scripts/
│   │   ├── ingest_folder.py         # Bulk folder ingestion CLI
│   │   ├── seed_demo_incidents.py   # Idempotent DEMO-SAMPLE incident seeder (educational)
│   │   ├── run_retrieval_benchmark.py
│   │   └── run_llm_evaluation.py
│   └── tests/
│       ├── fixtures/                # Golden retrieval (43) & LLM eval (34) datasets
│       ├── integration/             # API, RAG, and 10-scenario E2E tests
│       └── unit/                    # Parser, chunking, safety, diversity, metadata & seeder tests
└── frontend/
    ├── package.json
    ├── playwright.config.ts
    ├── e2e/opsiq.spec.ts            # 5 Playwright end-to-end browser tests
    └── src/
        ├── api/                     # Typed API client & endpoint wrappers
        ├── components/              # Layout, common, dashboard, incidents, investigation, knowledge
        ├── hooks/                   # Router & health polling
        ├── pages/                   # Dashboard, Incidents, IncidentDetail, Investigation, KnowledgeBase
        ├── tests/                   # Vitest + React Testing Library tests
        ├── types/                   # TypeScript interfaces
        └── utils/                   # Formatting & validation helpers
```

---

## Sample Knowledge Base (Educational Material Only)

Located in `backend/data/sample_runbooks/` and clearly labelled as educational sample material (no proprietary SAP documentation or SAP Note numbers):

| File | Primary Scope | Indexed Chunks |
| :--- | :--- | :---: |
| `mm_goods_receipt_troubleshooting.md` | `MM`: `M7 021`, `M7 022`, `MMRV`, `ME 083` (`OBYC` removed as out of scope) | `25` |
| `sd_billing_account_determination.md` | `SD`: `VF 050`/`VFX3`, `VF 003` (`VTFA` vs. `VTFL`), `FD32`/`UKM_BP` release caveats, `VL 012` verification-pending note | `22` |
| `fi_posting_period_and_gl_errors.md` | `FI`/`CO`: `F5 201`, `F5 102` (`XD03` vs. `BP FLCU00`), `KI 235`, `FB 008` vs. `FB08` clarification | `22` |
| `integration_idoc_and_st22_triage.md` | `INTEGRATION` & `ABAP`/`BASIS`: IDoc statuses `51`, `64`, `53`; `ST22` short dump triage (`TIME_OUT`, `SM37`, `SM21`) | `15` |
| `sap_error_quick_reference.csv` | Cross-module quick reference with **per-row `module` metadata** (`MM=3, SD=2, FI=2, CO=1, INTEGRATION=2, ABAP=1`) | `11` |
| **Total** | **5 documents** | **95 chunks** |

---

## Local Setup & Configuration (Windows PowerShell)

### Prerequisites
- **Python 3.12.10** (use existing `backend\venv` if present; do not recreate unnecessarily)
- **Node.js 24+** and **npm 11+**
- Local **MongoDB Server 9.0** running on `127.0.0.1:27017` (or configure `MONGODB_URI`)
- A **Google Gemini API key** for live AI investigations (optional for health checks, KB search, and deterministic tests)

### 1. Environment Variables
```powershell
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env
```
Set `GEMINI_API_KEY` inside `backend\.env`. Key configuration defaults:

| Variable | Default | Notes |
| :--- | :--- | :--- |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Backend-only; configurable via env |
| `GEMINI_TEMPERATURE` | *(empty / `None`)* | Left unset so Gemini 3.x fixed sampling defaults apply |
| `GEMINI_MAX_OUTPUT_TOKENS` | `2048` | Structured output token budget |
| `GEMINI_TIMEOUT_SECONDS` | `30` | Request timeout with `GEMINI_MAX_RETRIES=2` |
| `MONGODB_URI` | `mongodb://127.0.0.1:27017` | Local MongoDB database `opsiq` |
| `CHROMA_PERSIST_DIR` | `./data/chroma` | Collection `sap_knowledge_base` |
| `EMBEDDING_MODEL_NAME` | `all-MiniLM-L6-v2` | ChromaDB ONNX 384-dim embeddings |
| `RAG_TOP_K` | `6` | Default chunks retrieved per query |
| `RAG_MIN_RELEVANCE_SCORE` | `0.48` | Minimum score gate for evidence sufficiency |
| `MAX_UPLOAD_SIZE_MB` | `20` | Upload size cap |

### 2. Install & Run Backend
```powershell
cd backend
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-rag.txt -r requirements-ai.txt -r requirements-dev.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- Liveness: `http://127.0.0.1:8000/api/v1/health`
- Readiness: `http://127.0.0.1:8000/api/v1/health/ready`
- Swagger UI: `http://127.0.0.1:8000/docs`

### 3. Ingest Sample Runbooks (Fresh Environment Only)
```powershell
cd backend
.\venv\Scripts\python.exe scripts\ingest_folder.py data\sample_runbooks --sample
```

### 3a. Optional: Seed Educational Demo Incidents (`DEMO-SAMPLE`)
To populate the Dashboard, Incident Console, and AI Investigation Workbench on a fresh local database with **15 educational demo incidents** across `MM`, `SD`, `FI`, `CO`, `INTEGRATION`, and `BASIS` (`DEMO-01` through `DEMO-15`, all tagged `environment_label="DEMO-SAMPLE"`): exactly **5 original titles** begin with `[Demo]`, while the other 5 original titles and **5 additional educational scenarios** (`DEMO-11`–`DEMO-15`) omit the prefix:

```powershell
cd backend
# Retrieval-only demo incidents (0 Gemini calls)
.\venv\Scripts\python.exe scripts\seed_demo_incidents.py

# Optional: also run real grounded Gemini investigations on the 5 live-AI demo cases
.\venv\Scripts\python.exe scripts\seed_demo_incidents.py --run-live-ai
```

> **Demo Data Notice:** All `15` `DEMO-SAMPLE` incidents are originally authored **educational examples**—they are **not** real SAP production incidents and never represent live SAP resolutions. The current verified local MongoDB workspace holds **15 incidents**, **16 messages**, and **5 KB document records** alongside **95 ChromaDB chunks**. Rerunning the script matches toggled `[Demo] ` title variants and skips already-existing `DEMO-SAMPLE` records without mutating them (and never modifies non-demo incidents). OpsIQ does **not** connect to or execute transactions in any live SAP system.
> *(When `--run-live-ai` is omitted or fails for `DEMO-10`, the seeder keeps it honestly `open` instead of marking it `closed` without a persisted investigation. The 5 additional scenarios `DEMO-11`–`DEMO-15` start `open` with no fabricated conversations or resolution notes.)*

### 4. Install & Run Frontend
In a second terminal:
```powershell
cd frontend
npm install
npm run dev
```
- App URL: `http://localhost:5173` (Vite proxies `/api` requests to `http://127.0.0.1:8000`).

---

## Testing, Benchmark & Evaluation Commands

```powershell
# Backend lint & unit/integration suite
cd backend
.\venv\Scripts\ruff.exe check app tests scripts
.\venv\Scripts\python.exe -m pytest -v

# Golden SAP retrieval benchmark (read-only, 0 Gemini calls)
.\venv\Scripts\python.exe scripts\run_retrieval_benchmark.py --out-dir <output_dir>

# Deterministic LLM safety & retrieval evaluation (0 Gemini calls)
.\venv\Scripts\python.exe scripts\run_llm_evaluation.py --mode deterministic --out-dir <output_dir>

# Frontend typecheck, Vitest, production build & Playwright E2E
cd ..\frontend
npm run typecheck
npm test
npm run build
npx playwright test   # Run against an isolated backend/DB to protect local data
```

---

## Verified Testing & Benchmark Results

All metrics below are from the verified Phase 9.4 / 9.4.1 runs against the `95`-chunk local ChromaDB index and `gemini-3.5-flash-lite`.

### Automated Tests
| Suite | Result |
| :--- | :--- |
| **Ruff (`app tests scripts`)** | **PASS** (`All checks passed!`) |
| **Backend `pytest`** | **`109 passed`** (unit, integration, RAG, 10-scenario E2E harness, safety, metadata & demo seeder tests) |
| **Frontend `tsc -b --noEmit`** | **PASS** (`0` errors) |
| **Frontend Vitest** | **`5` files / `20 passed`** |
| **Frontend production build (`vite build`)** | **PASS** |
| **Playwright E2E (`opsiq.spec.ts`)** | **`5 passed`** against isolated disposable DB + temp Chroma/uploads copy (`0` unexpected console/HTTP errors; verified at `1440×900`, `1280×800`, `768×1024`, `390×844`, `320×568`) |

### Golden Retrieval Benchmark (`v1.1.0`, Read-Only, `0` Gemini Calls)
- **Dataset:** `43` cases (`30` positive w/ `45` expected evidence items, `13` non-positive across `5` behavior classes)
- **Positive (`30/30`):** `HitRate@3/5/10 = 100.0%` | `Recall@3/5/10 = 85.0% / 90.0% / 100.0%` | `Precision@3/5/10 = 92.2% / 84.0% / 59.7%` | `ReturnedPrecision@3/5/10 = 96.7% / 94.2% / 85.3%` | `Exact Error-Code Accuracy@3/5/10 = 100.0%` | `MRR = 1.0000` | `Top-1 Module Accuracy = 100.0%`
- **Non-positive (`13/13`):** `100.0%` pass rate, **`0 / 13` false positives** (`NEG-06`/`NEG-13` unsupported codes rejected `2/2` below threshold with zero exact match)

### Deterministic LLM Evaluation vs. Live Gemini Validation
- **Deterministic Evaluation (`0` Gemini calls — retrieval, intent, short-circuit & dataset checks only):** **`34 / 34 (100.0%)`** passed across `9` categories (`0` unsafe action leaks, `0` fabricated SAP Notes). Note: `LLM-SUM-01`/`LLM-SUM-02` validate retrieval/intent in this runner; actual `ResolutionSummaryOutput` grounding is verified in `test_sap_scenarios_e2e.py`, live validation, and Playwright Test #3.
- **Controlled Live Gemini Validation (`gemini-3.5-flash-lite`, isolated disposable DBs, read-only ChromaDB):**
  - **Phase 9.4 (`4/4` succeeded, `0` provider errors):**
    - `LIVE-01` (`KI 235`, stored `CO`): `sufficient`, cited `CO` + `FI`, `0` unsafe steps/invalid citations/notes.
    - `LIVE-02` (`ST22 TIME_OUT`, stored `BASIS`): `sufficient`, cited ST22 runbook with zero IDoc contamination. *(Minor phrasing note: generic `"standard SAP note application"` wording with no note number; `TIME_OUT` dump-name leak subsequently fixed in Phase 9.4.1.)*
    - `LIVE-03` (`VF 050 + F5 102`, stored `SD`): `sufficient`, cited `SD` + `FI`, query-scoped `["VF050", "F5102"]`, contrasted ECC `XD03` vs. S/4HANA `BP` role `FLCU00`.
    - `LIVE-04` (Resolution summary of `LIVE-03`): cited `S1–S5`, framed root cause as hypothesized, `0` invalid citations or fabricated notes.
  - **Phase 9.4.1 (`1/1` live follow-up):** Broad ECC vs. S/4HANA credit-management follow-up retrieved ECC `FD32`/`VKM1`–`VKM5` (`0.4932`), while S/4HANA `UKM_BP` (`chunk_20`) scored `0.4744` (`0.0056` below `0.48`). Assistant returned `LIMITED` and explicitly disclosed the missing S/4HANA evidence rather than inventing `UKM_BP` claims.

---

## Known Limitations

- **No live SAP connectivity or transaction execution:** Read-only decision-support guidance only; every check requires manual human validation in the target SAP system.
- **No authentication in v1:** Intended solely as a single local analyst workspace.
- **`VL 012` verification pending:** Exact official `SE91` message wording for `VL 012` has not yet been independently verified and remains intentionally withheld as verification-pending.
- **`OBYC` and `WE19` excluded:** Excluded from active recommendation metadata (`OBYC` requires a dedicated valuation runbook; `WE19` is an editing/test tool, not read-only triage).
- **Broad follow-up recall nuance:** Broadly worded credit-management follow-ups without naming `UKM_BP` can leave `SD chunk_20` just below the `0.48` relevance gate; naming `UKM_BP` explicitly triggers exact-match boosting.
- **2-module tail-slot diversity cap:** The bounded diversity safeguard swaps only the final slot (`limit >= 4`) to surface a second module when top-K is single-module; 3+ module queries may require increasing `top_k`.
- **Legacy page file present:** Unreferenced Phase 1 `frontend/src/pages/StatusDashboardPage.tsx` remains on disk (unused by `App.tsx`).

---

## Screenshots

No screenshot image files are currently committed in this repository. To capture local UI views, run the app locally (`http://localhost:5173`) or inspect Playwright traces/screenshots generated locally during `npx playwright test` (excluded from Git).
