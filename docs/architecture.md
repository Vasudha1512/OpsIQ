# OpsIQ — System Architecture

OpsIQ is a local-first, single-analyst SAP Support & Troubleshooting Copilot MVP. It provides **read-only, evidence-grounded troubleshooting guidance** with **no live SAP integration**, **no SAP transaction execution**, and **no authentication in v1** (not intended for production or enterprise deployment without auth, secret management, and operational hardening).

---

## 1. High-Level Component Architecture

```text
React 19 + TypeScript + Vite (127.0.0.1:5173)
  └── /api proxy -> FastAPI Backend (127.0.0.1:8000)
        ├── API Layer (app/api/v1/{health,knowledge,incidents}.py)
        ├── Services (knowledge_service, incident_service, sap_parser, intent_guard)
        ├── RAG Engine (loaders, chunking, embeddings, vector_store, retriever,
        │               prompts, gemini_client, guardrails, investigation_chain, benchmark)
        └── Persistence
              ├── MongoDB 9.0 (kb_documents, incidents, messages)
              └── ChromaDB 1.5.9 (persistent cosine collection: sap_knowledge_base, 95 chunks)
```

---

## 2. Frontend Architecture (`frontend/src/`)

- **Theme & Design System:** Light-only enterprise SaaS palette (navy sidebar, slate backgrounds, teal/blue accents, Lucide icons); zero dark-mode variants.
- **Routing (`hooks/useRouter.tsx`, `App.tsx`):**
  - `/` — `DashboardPage`: live service readiness, KB doc/chunk counts with document-level module coverage chips (noting CSV per-row tags in ChromaDB), all 5 incident statuses (incl. `Closed`), SAP Module Distribution and Priority Distribution bar charts (`limit: 200` with honest sampling disclosure if exceeded), recent incidents, and quick actions backed solely by real API data.
  - `/incidents` — `IncidentsPage`: paginated list, search, status/module/priority filters, create modal, and confirmed delete.
  - `/incidents/:id` — `IncidentDetailPage`: metadata/status updates, persisted conversation history, and handoff to Investigation Workbench.
  - `/investigate` & `/investigate/:id` — `InvestigationPage`: three-column workbench (Investigation Workspace, Conversation Thread, Evidence & Citations panel), responsive mobile/tablet collapsible drawers, collapsible `InvestigationCard` sections (`Recommended Investigation Steps` open on latest turn), expandable `SummaryCard` with clipboard copy, deterministic timestamp tie-breaking, message deduplication, stale-request protection, and **MongoDB-backed history restoration across navigation and browser refresh** (in-memory `lastInvestigatedIncidentId` in `useRouter.tsx` restores the active incident when returning to bare `/investigate`, auto-restores the latest incident with persisted history on a fresh bare load, and always fetches fresh follow-ups, citations, and `resolution_summary` directly from MongoDB).
  - `/knowledge` — `KnowledgeBasePage`: upload/validation, list/filter, chunk preview modal, reindex, delete, and direct semantic + exact-match KB search.
- **API Client (`src/api/`):** Typed `fetch` wrappers (`client.ts`, `health.ts`, `incidents.ts`, `knowledge.ts`); zero API keys or `VITE_GEMINI*` variables in frontend code.
- **Note:** Legacy Phase 1 `src/pages/StatusDashboardPage.tsx` remains in the directory but is unreferenced by `App.tsx`.

---

## 3. Backend API Layer (`backend/app/api/v1/`)

| Area | Endpoint | Purpose |
| :--- | :--- | :--- |
| **Health** | `GET /api/v1/health` | Liveness check and explicit safety flags (`live_sap_integration: false`, `transaction_execution: false`, `authentication_enabled: false`) |
| | `GET /api/v1/health/ready` | Live MongoDB ping, ChromaDB chunk count, and backend-only Gemini configuration status (no key exposure) |
| **Knowledge Base** | `POST /api/v1/knowledge/upload` | Validate, deduplicate (SHA-256), chunk, embed, and persist document across ChromaDB + MongoDB |
| | `GET /api/v1/knowledge` | List/filter registered KB documents |
| | `POST /api/v1/knowledge/search` | Direct semantic + exact-match SAP retrieval (no LLM call) |
| | `GET /api/v1/knowledge/{doc_id}` | Document metadata and indexing status |
| | `GET /api/v1/knowledge/{doc_id}/chunks` | Ordered chunk and metadata preview from ChromaDB |
| | `POST /api/v1/knowledge/{doc_id}/reindex` | Re-chunk and re-embed stored source file |
| | `DELETE /api/v1/knowledge/{doc_id}` | Consistent delete from ChromaDB, uploads, and MongoDB |
| **Incidents & AI** | `POST /api/v1/incidents` | Create incident with automatic SAP token extraction and module classification |
| | `GET /api/v1/incidents` | Paginated listing with status, module, priority, and text search filters |
| | `GET /api/v1/incidents/{id}` | Incident details + message count |
| | `PATCH /api/v1/incidents/{id}` | Update title, status, priority, module, analyst mode, or resolution notes |
| | `DELETE /api/v1/incidents/{id}` | Delete incident and cascade-delete associated messages |
| | `POST /api/v1/incidents/{id}/analyze` | Grounded initial investigation (optional `analyst_mode`, `module_override`, `top_k`) |
| | `POST /api/v1/incidents/{id}/messages` | Grounded follow-up turn using conversation history + fresh retrieval |
| | `GET /api/v1/incidents/{id}/messages` | Paginated conversation history |
| | `POST /api/v1/incidents/{id}/summary` | Generate and persist a cited resolution/handoff summary |

---

## 4. Persistence Layer

- **MongoDB 9.0 (`app/db/`):** Async `pymongo` client (`MongoManager`) with indexed collections:
  - `kb_documents`: Document ID, title, filename, stored path, SHA-256 hash, module, doc/source type, `is_sample_material`, chunk count, and status.
  - `incidents`: Incident ID, title, description, classification `module`, priority, status (`open`, `investigating`, `escalated`, `resolved`, `closed`), analyst mode, parsed SAP tokens (`error_codes`, `t_codes`, `dump_names`, `idoc_statuses`), resolution notes, and persisted `resolution_summary`.
  - `messages`: Message ID, `incident_id`, role (`user`/`assistant`), content, analyst mode, structured investigation output, citations, validation report, `evidence_status`, `parsed_tokens`, `model_info`, and `created_at`.
- **ChromaDB 1.5.9 (`app/rag/vector_store.py`):** Local persistent cosine collection (`sap_knowledge_base`) storing chunk text, normalized 384-dim embeddings, and comma-packed metadata tokens (`error_codes`, `t_codes`, `dump_names`, `idoc_statuses`, per-chunk `module`, `page_number`, `section_title`, `doc_id`, `chunk_index`).

---

## 5. RAG Ingestion, Parsing & Chunking Pipeline

1. **Document Loaders (`loaders.py`):** Validates extensions (`.pdf`, `.md`, `.txt`, `.csv`, `.json`), MIME types, UTF-8 decoding, JSON syntax, PDF magic bytes (`%PDF-`), and size (`MAX_UPLOAD_SIZE_MB=20`). CSV loading preserves per-row `module` metadata instead of assigning one module to the entire file.
2. **SAP Token Extraction (`sap_parser.py`):**
   - Message-class error codes normalized (`F5 201` → `F5201`, `VF 003` → `VF003`).
   - Transaction codes from a curated `KNOWN_T_CODES` dictionary, including context-guarded `BP` extraction.
   - Sentence-scoped `classify_t_codes()` separates active T-codes from excluded-only mentions (`OBYC` out of scope; `WE19` non-read-only editing/test tool) so warning sentences do not register excluded tools as active recommendations.
   - ABAP runtime dump names (`KNOWN_DUMP_NAMES`, e.g., `TIME_OUT`, `DBSQL_SQL_ERROR`) tracked separately from `error_codes`.
   - IDoc statuses (`51`, `53`, `64`, etc.) extracted across plain text, Markdown backticks, bold text, headings, and lists.
3. **Scenario-Aware, Token-Bounded Chunking (`chunking.py`):** Splits Markdown runbooks at scenario boundaries, repeats parent scenario headings on continuation chunks, and enforces the `all-MiniLM-L6-v2` 256-token embedding limit using the model tokenizer (5 sample runbooks → **95 chunks**, `0 > 256` tokens).
4. **Embeddings (`embeddings.py`):** Uses ChromaDB's built-in `ONNXMiniLM_L6_V2` (`onnxruntime` + `tokenizers`, 384-dim) identically for document ingestion and query embedding. Replaced `sentence-transformers`/PyTorch after Windows Application Control blocked the `regex` DLL required by `transformers`.

---

## 6. Retrieval, Cross-Module Scoping & Determinism (`retriever.py`, `incident_service.py`)

- **Query Composition (`build_retrieval_query`):** Uses `follow_up_question` verbatim on follow-up turns. On initial analysis, drops explicitly non-SAP titles (`non-sap`/`not sap`) and generic titles lacking SAP signals (when description length `>= 20`) to avoid semantic bleed.
- **Hybrid Scoring:** Cosine semantic similarity + deterministic exact-match boosts:
  - `ERROR_CODE_BOOST = 0.25` (capped at `MAX_ERROR_CODE_BOOST = 0.35`)
  - `TCODE_BOOST = 0.10` (capped at `MAX_TCODE_BOOST = 0.15`)
  - `TCODE_DEFINITION_BOOST = 0.30` strictly for short (`<= 12` words), unrestricted, single-T-code, zero-error-code definition/display questions (`what does/is`, `explain`, `describe`, `how do i display/view/check/inspect/review/use`)
  - `DUMP_OR_IDOC_BOOST = 0.15`
  - Text fallback never boosts or reports excluded-only `OBYC`/`WE19` T-codes.
- **Cross-Module Retrieval Scoping:** `IncidentService` passes `incident_module` (stored/auto-inferred label) separately from `explicit_module` (analyst-supplied `module_override`). Only `module_override` acts as a hard ChromaDB `module_filter`, preventing inferred labels from hiding cross-module evidence (e.g., `MM`+`FI`, `SD`+`FI`, `CO`+`FI`, or `BASIS`-labelled `ST22` dumps).
- **Bounded Cross-Module Diversity & Deterministic Tie-Breaking:**
  - Sorting key: `(-final_score, -exact_match_boost, -semantic_score, chunk_id)` — equal-score ties always resolve deterministically by ascending `chunk_id`.
  - When `module_filter is None`, `limit >= 4`, query names `>= 2` SAP identifiers (`error_codes + t_codes`), and all top-K hits belong to one module, only the tail slot (`top_hits[-1]`) may be swapped with the highest-scoring exact-matched hit from another module within `CROSS_MODULE_DIVERSITY_MAX_GAP = 0.15` (evaluated via `Decimal(str(...))` to eliminate IEEE-754 drift).
- **Relevance & Unsupported-Code Gates:** Minimum relevance score is `RAG_MIN_RELEVANCE_SCORE = 0.48`. If a query names explicit SAP error code(s) and none match any retained chunk, `below_threshold=True` triggers deterministic insufficient-evidence refusal without calling Gemini.

---

## 7. Gemini Integration, Grounding & Safety Guardrails

- **Client (`gemini_client.py`):** Backend-only LangChain `ChatGoogleGenerativeAI` wrapper using `SecretStr` for `GEMINI_API_KEY`. Default model `gemini-3.5-flash-lite`; `GEMINI_TEMPERATURE` defaults to `None` (omitted so Gemini 3.x fixed sampling defaults apply). Never invoked during app startup; maps auth, rate-limit, timeout, and HTTP `503`/`UNAVAILABLE` errors safely without leaking secrets.
- **Intent Guard (`intent_guard.py`):** Detects SAP Note requests, mutating/execution requests (while allowing plain read-only explanation questions), and excluded workflow T-codes (`OBYC`, `WE19`).
- **Prompting (`prompts.py`):** Formats retrieved chunks as `[S1]..[Sk]` with module, doc type, page, relevance, educational-sample label, and token metadata. Supports `junior_guided` and `senior_concise` modes and instructs the model not to echo unrelated header error codes or ABAP dump names into `supported_error_codes`.
- **Post-Generation Validation (`guardrails.py`, `investigation_chain.py`):**
  1. Strips invalid `[S*]` references and drops ungrounded `documented_facts`.
  2. Redacts unverified `SAP Note <number>` mentions across all prose fields and summaries.
  3. Removes mutating or excluded action steps (`is_unsafe_mutating_step`) before setting `is_read_only=True` and `requires_human_validation=True` on surviving steps.
  4. Filters `supported_error_codes` against cited retrieved sources (`used_sources`), scopes to explicit `query_error_codes` when present (otherwise cited answer prose), omits ABAP dump names (`KNOWN_DUMP_NAMES`, e.g. `TIME_OUT`) without mislabelling them unverified, and records genuinely unverified codes in `removed_unverified_error_codes`.
  5. Enforces per-code partial-match consistency: when `missing_error_codes` is non-empty and valid cited facts/steps exist, forces `insufficient_evidence=False` and `evidence_status=LIMITED` with explicit `knowledge_gaps`.
- **Resolution Summaries:** Built strictly from unique sources cited across prior conversation turns (`build_summary_messages` + `validate_summary_output`), stripping invalid citations and unverified SAP Notes and distinguishing hypothesized vs. confirmed root causes.

---

## 8. Testing, Benchmark & Evaluation Architecture

- **Unit & Integration Tests (`backend/tests/`, `109 passed`):**
  - Parser, loader, chunking (incl. `<= 256` token check across all 5 runbooks), config, Gemini error mapping, guardrails, intent guard, `TIME_OUT` dump-name separation, cross-module scoping, `Decimal` `0.15` diversity boundary tests, demo seeder safety tests (`test_seed_demo_incidents.py`), API lifecycle tests, and the 10-scenario E2E harness (`test_sap_scenarios_e2e.py`) using disposable `opsiq_test_s9_*` MongoDB DBs and read-only 95-chunk ChromaDB.
- **Educational Demo Seeder (`backend/scripts/seed_demo_incidents.py`):**
  - Idempotent CLI utility managing **15** `DEMO-SAMPLE` educational incidents (`DEMO-01`–`DEMO-15`; **5** original titles begin with `[Demo]`, plus **5** additional open educational scenarios without fabricated conversations or resolution notes) via existing `IncidentService`, `InvestigationChain`, and read-only `KnowledgeRetriever` calls (zero raw MongoDB inserts, zero ChromaDB writes, zero fabricated AI output). Current verified local state: **15** incidents, **16** messages, **5** KB documents in MongoDB and **95** chunks in ChromaDB. Existing `DEMO-SAMPLE` records (matched across `[Demo] ` prefix variants) are skipped before any write call, leaving them and non-demo records completely untouched. On fresh runs, `DEMO-10` is marked `closed` with an explicit educational `resolution_notes` string only when its live Gemini investigation succeeds; otherwise it remains honestly `open`.
- **Golden Retrieval Benchmark (`app/rag/benchmark.py`, `scripts/run_retrieval_benchmark.py`):**
  - Dataset `v1.1.0` (`43` cases: `30` positive w/ `45` evidence items, `13` non-positive across `5` behavior classes). Measures `HitRate@K`, `Recall@K`, fixed-denominator `Precision@K`, `ReturnedPrecision@K`, exact error-code accuracy, `MRR`, top-1 module accuracy, and non-positive false positives (`30/30` positive, `13/13` non-positive, `0` FP).
- **LLM Evaluation (`scripts/run_llm_evaluation.py`, `tests/fixtures/sap_llm_golden_dataset.json`):**
  - `34` cases across `9` categories. Deterministic mode (`34/34`, `0` Gemini calls) verifies retrieval, intent restrictions, and short-circuiting. Live mode validates end-to-end grounding, citations, safety, and provider handling (Phase 9.4: `4/4` live scenarios; Phase 9.4.1: `1/1` credit-management follow-up).
- **Frontend & Browser E2E:**
  - Vitest + React Testing Library (`5` files, `20 passed`), TypeScript (`tsc -b --noEmit`), Vite production build.
  - Playwright E2E (`frontend/e2e/opsiq.spec.ts`, `5 passed` against isolated disposable DB + temp Chroma/uploads copy across 5 desktop/tablet/mobile viewports).

---

## 9. Known Boundaries & Deferred Verification

- **No live SAP integration or transaction execution; no authentication in v1.**
- **`VL 012`:** Exact official `SE91` wording remains unverified and intentionally marked verification-pending inside `sd_billing_account_determination.md`.
- **`OBYC` & `WE19`:** Excluded from active recommendation metadata while warning/scope caveats remain readable.
- **Broad follow-up recall nuance:** Asking broadly about `"S/4HANA credit management"` without naming `UKM_BP` can place `SD chunk_20` slightly below `0.48`; the assistant discloses the gap rather than fabricating unretrieved guidance.
- **Summary evaluation in CLI runner:** `LLM-SUM-01` and `LLM-SUM-02` validate retrieval/intent in deterministic CLI mode; actual `ResolutionSummaryOutput` validation runs in `test_sap_scenarios_e2e.py`, live validation, and Playwright E2E.

---

## Public Demo Security, Quotas & Cleanup (Phases 10.6.2–10.6.6)

- **Anonymous Session Isolation (`DEMO_SESSION_ISOLATION_ENABLED=true`):**
  - Server-side `demo_sessions` records store only SHA-256 hashes of opaque `HttpOnly` cookie tokens (`__Host-opsiq_session` in HTTPS production).
  - Read-only `demo_incident_templates` (15) and `demo_message_templates` (12 attached messages, excluding 4 legacy orphans) are cloned idempotently with fresh UUIDs per session.
  - All `IncidentRepository` and `MessageRepository` queries strictly require a non-empty `session_id`; local single-analyst development uses the explicit internal scope `"local"`.
  - Knowledge Base writes (`POST /upload`, `POST /{doc_id}/reindex`, `DELETE /{doc_id}`) return `403` when `DEMO_SESSION_ISOLATION_ENABLED=true` and `KNOWLEDGE_PUBLIC_WRITES_ENABLED=false`.
- **Anonymous AI Usage Quotas (`ai_usage_quotas`):**
  - Atomic MongoDB-backed per-session reservation protects `POST /incidents/{id}/analyze`, `POST /incidents/{id}/messages`, and `POST /incidents/{id}/summary` (defaults: `6` requests per `600s` rolling window, `20` per UTC day).
  - Failed provider calls and `none_insufficient_evidence` short-circuits refund their reserved slot; `404` checks run before reservation.
  - Secondary rate limit on *new* `POST /session/start` calls (`20` per `600s`) uses a one-way hashed client host bucket without affecting valid session resumes.
- **Expired Session Cleanup (`backend/scripts/cleanup_expired_sessions.py`):**
  - `demo_sessions` intentionally has no MongoDB TTL index.
  - Cleanup deletes owned `messages`, then `incidents`, verifies `0` remain, deletes `ai_usage_quotas`, and only then removes the `demo_sessions` document (retaining it on partial failure for safe retry).
  - Explicitly excludes `session_id="local"`, active sessions, templates, KB documents, and ChromaDB. Dry-run is default; `--apply` requires `--confirm-db <db_name>`.
- **Production Cookie & Origin Topology:**
  - `APP_ENV=production` with `DEMO_SESSION_ISOLATION_ENABLED=true` enforces `SESSION_COOKIE_SECURE=true`, non-empty `https://`-only `CORS_ORIGINS` and `SESSION_ALLOWED_ORIGINS`, and prohibits wildcard `*` with credentials.
  - **Same-site HTTPS deployment** (e.g., frontend and `/api/v1` reverse-proxied under the same registrable site): use `SESSION_COOKIE_SAMESITE=lax` and `SESSION_COOKIE_NAME=__Host-opsiq_session`.
  - **Cross-site HTTPS deployment** (frontend and API hosted on different registrable sites): use `SESSION_COOKIE_SAMESITE=none`, `SESSION_COOKIE_SECURE=true`, and exact `https://` origin allowlists in `CORS_ORIGINS` and `SESSION_ALLOWED_ORIGINS`.
