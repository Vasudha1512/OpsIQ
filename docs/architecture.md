# OpsIQ — Approved Architecture Summary

## Stack
- **Frontend:** React, Vite, TypeScript, Tailwind CSS
- **Backend:** Python 3.12, FastAPI, Pydantic v2
- **Database:** MongoDB 9.0 (`pymongo` `AsyncMongoClient`)
- **RAG & Embeddings (Phase 2):** ChromaDB `1.5.9` (local persistent, cosine space), **ChromaDB `ONNXMiniLM_L6_V2`** (`all-MiniLM-L6-v2`, 384-dim via `onnxruntime` + `tokenizers`), `langchain-text-splitters`, `pypdf`
  - *Decision update:* Switched from `sentence-transformers` / PyTorch to ChromaDB's built-in ONNX `all-MiniLM-L6-v2` runtime because Windows Application Control blocked the `regex` DLL required by `transformers`/`sentence-transformers`. Same 384-dim `all-MiniLM-L6-v2` embeddings, much smaller footprint, zero `regex`/`torch` dependency.
- **AI Copilot (Phase 3 — verified live):** Gemini API (`langchain-google-genai`), LangChain (`requirements-ai.txt`), default model **`gemini-3.5-flash-lite`** (configurable via `GEMINI_MODEL`; `GEMINI_TEMPERATURE` is optional and defaults to `None` so Gemini 3.x fixed sampling defaults apply without warnings).
  - *Model verification note:* `gemini-2.5-flash` returned HTTP `404` (retired for new users) and `gemini-3.8-flash` timed out past 45s during live testing; `gemini-3.5-flash-lite` succeeded live in ~4s and is the model recommended by Google's API response.
- **Testing:** `pytest` + `httpx`, Vitest + React Testing Library, Playwright E2E (Phase 6)

## Approved Decisions
1. **TypeScript** for the React frontend.
2. **`all-MiniLM-L6-v2` (384-dim)** via ChromaDB's **ONNX Runtime** embedding function (`ONNXMiniLM_L6_V2`) for both document ingestion and query embedding.
3. **Starter sample runbooks** — 5 originally authored, clearly labelled educational SAP troubleshooting runbooks (`MM`, `SD`, `FI`, `INTEGRATION`/`ABAP`/`BASIS`, CSV quick ref) — no fabricated SAP Notes or proprietary documentation.
4. **No authentication in v1** (single local analyst workspace).
5. **Existing `backend/venv`** (Python 3.12.10) is preserved and reused.

## Core Guardrails
- No mock AI responses or fake functionality.
- `GEMINI_API_KEY` stays backend-only via `.env` / environment variables.
- AI outputs (Phase 3) must cite retrieved ChromaDB chunks (`[S1]`, `[S2]`) and flag insufficient KB evidence below `RAG_MIN_RELEVANCE_SCORE`.
- Explicit UI and system-prompt statements: **no live SAP integration** and **no execution of SAP transactions**.

## Phased Delivery (3.5-Day MVP Scope)
- **Phase 1 (Approved):** Project scaffold, FastAPI app & health/readiness endpoints, React + Vite + TS + Tailwind status dashboard, env templates, baseline tests.
- **Phase 2 (Verified):** SAP parser, validated PDF/MD/TXT/CSV/JSON loaders, SAP-aware chunking, ONNX `all-MiniLM-L6-v2` embeddings, persistent ChromaDB store, exact-match boosting, MongoDB `kb_documents` registry, KB REST APIs, CLI bulk ingest script, and 5 educational sample runbooks.
- **Phase 3 (Pending approval):** Gemini + LangChain grounded investigation pipeline, Error Decoder, Incident History, feedback & promote-to-KB loop.
- **Phase 4:** Expanded backend unit, integration & live-AI tests.
- **Phase 5:** Full frontend views (Investigate, Error Decoder, KB Manager, Incident History, Diagnostics).
- **Phase 6:** Frontend & Playwright E2E tests, polish, documentation.
