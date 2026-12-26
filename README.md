# OpsIQ — AI-Powered SAP Support & Troubleshooting Copilot

OpsIQ helps junior SAP analysts and experienced SAP support teams investigate incidents, retrieve grounded knowledge, understand SAP errors, and generate evidence-based troubleshooting checklists.

> **Important Scope & Safety Notice**
> - **No live SAP integration:** OpsIQ does not connect to any SAP ERP or S/4HANA system.
> - **No transaction execution:** OpsIQ never executes SAP transactions. All outputs are read-only guidance for analysts to verify manually.
> - **Backend-only API keys:** `GEMINI_API_KEY` is read exclusively by the FastAPI backend and is never exposed to the browser or frontend bundle.
> - **Authentication:** Single local analyst workspace (no auth for v1).

---

## Project Status

| Phase | Scope | Status |
| :--- | :--- | :--- |
| **Phase 1** | Monorepo scaffold, FastAPI core + health/readiness API, React + Vite + TS + Tailwind shell, configs & baseline tests | Completed & Approved |
| **Phase 2** | RAG engine (ChromaDB ONNX `all-MiniLM-L6-v2`, persistent vector store, SAP parser, document loaders, MongoDB KB registry, KB APIs & 5 educational sample runbooks) | Completed (awaiting review) |
| **Phase 3** | Grounded Gemini + LangChain copilot (`gemini-3.5-flash-lite`, optional `GEMINI_TEMPERATURE`), citation guardrails, incident & conversation APIs, live-verified | Completed (awaiting Phase 4) |
| **Phase 4** | Backend unit, integration & live-AI test suite | Pending |
| **Phase 5** | Full React UI workspaces (Investigate, Error Decoder, KB Manager, Incident History, Diagnostics) | Pending |
| **Phase 6** | Frontend & Playwright E2E tests, polish & final docs | Pending |

---

## Folder Structure

```text
OpsIQ/
├── .env.example
├── .gitignore
├── README.md
├── docs/
│   └── architecture.md
├── backend/
│   ├── venv/                  # Existing Python 3.12.10 virtual environment
│   ├── requirements.txt       # Phase 1 runtime dependencies
│   ├── requirements-rag.txt   # Phase 2 RAG & AI dependencies (install in Phase 2)
│   ├── requirements-dev.txt   # Test & lint dependencies
│   ├── pyproject.toml
│   ├── .env.example
│   ├── app/
│   │   ├── main.py
│   │   ├── core/              # Settings, logging, exceptions
│   │   ├── db/                # Async MongoDB client manager
│   │   ├── api/v1/            # REST endpoints (health & readiness)
│   │   ├── rag/               # Reserved for Phase 2
│   │   ├── services/          # Reserved for Phase 2/3
│   │   ├── schemas/           # Reserved for Phase 2/3
│   │   └── utils/             # Reserved for Phase 2/3
│   ├── data/                  # Gitignored local Chroma & upload dirs + sample_runbooks placeholder
│   └── tests/                 # Pytest unit & integration tests
└── frontend/
    ├── package.json
    ├── vite.config.ts
    ├── tsconfig.json
    ├── .env.example
    └── src/
        ├── api/               # Typed API client & health endpoints
        ├── types/             # TypeScript interfaces
        ├── components/layout/ # AppShell, DisclaimerBanner, StatusCard
        ├── pages/             # StatusDashboardPage
        └── tests/             # Vitest + React Testing Library tests
```

---

## Local Setup (Windows PowerShell)

### Prerequisites
- Python **3.12.10** (existing virtual environment at `backend\venv`)
- Node.js **24+** and npm **11+**
- Local **MongoDB Server 9.0** running on `127.0.0.1:27017` (or a remote `MONGODB_URI`)
- A **Gemini API key** (required starting Phase 3; optional for Phase 1 health check)

### 1. Configure Environment Variables
```powershell
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env
```
Edit `backend\.env` to set `GEMINI_API_KEY` and verify `MONGODB_URI`. Never commit `.env` files.

### 2. Backend Setup & Run
Using the existing virtual environment (do not recreate `backend\venv`):
```powershell
cd backend
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- Liveness: `http://127.0.0.1:8000/api/v1/health`
- Readiness: `http://127.0.0.1:8000/api/v1/health/ready`
- Swagger docs: `http://127.0.0.1:8000/docs`

### 3. Frontend Setup & Run
In a second terminal:
```powershell
cd frontend
npm install
npm run dev
```
- App URL: `http://localhost:5173` (Vite proxies `/api` requests to `http://127.0.0.1:8000`).

---

## Running Tests

### Backend (`pytest`)
```powershell
cd backend
.\venv\Scripts\python.exe -m pytest -v
```

### Frontend (`vitest` & build check)
```powershell
cd frontend
npm test
npm run build
```

---

## Key Decisions (Approved)
- **Frontend:** React + Vite + **TypeScript** + Tailwind CSS
- **Embedding Model:** `all-MiniLM-L6-v2` (384-dim, via ChromaDB's built-in `ONNXMiniLM_L6_V2` / `onnxruntime` runtime — no PyTorch, `transformers`, or `regex` required)
- **Starter Knowledge Base:** Small set of originally authored, clearly labelled SAP troubleshooting sample runbooks (added in Phase 2; no fabricated SAP Notes or proprietary docs)
- **Authentication:** None for v1 (single local analyst workspace)
- **Database:** MongoDB 9.0 (via `pymongo` async client)
