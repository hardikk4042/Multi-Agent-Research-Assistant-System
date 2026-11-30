# 🔬 ResearchMind — Multi-Agent AI Research & Document Intelligence

A production-ready, full-stack multi-agent system powered by **LangGraph**, **Gemini**, **ChromaDB (RAG)**, and **FastAPI** that researches any topic or analyses uploaded documents, verifies every claim, and lets you review findings before generating a polished Markdown report.

```
Gatherer (Web Search / RAG Vector Store) → Verifier → ⏸ Human Checkpoint → Writer
```

---

## 🏗️ Architecture

```mermaid
flowchart LR
    subgraph Frontend["React Frontend (Vite + nginx)"]
        UI["Dark Glassmorphism UI\nMode Toggle · Pipeline Tracker\nHITL Review Panel · Download"]
    end

    subgraph Backend["FastAPI Backend (Python 3.11)"]
        API["FastAPI\n/api/start-research\n/api/start-document\n/api/approve\n/api/status/:id\n/api/health"]
        subgraph LangGraph["LangGraph StateGraph"]
            G["🔍 Gatherer\nWeb Search (Tavily)\nor PDF/TXT Parser"]
            V["✅ Verifier\nCross-checks claims\nvs raw_sources"]
            INT["⏸ interrupt_before\n writer"]
            W["📄 Writer\nGemini-powered\nMarkdown report"]
            G --> V --> INT --> W
        end
        DB[("SQLite\ncheckpoints/state.db\nThread persistence")]
    end

    subgraph Evals["Eval Harness (evals/)"]
        DS["dataset.json\n20 benchmark cases"]
        EV["evaluator.py\nLLM-as-Judge\nGroundedness · Catch Rate\nCompleteness"]
        RUN["run_evals.py\nCLI runner\n--limit --filter --mode"]
    end

    UI -->|POST /api/start-research\nPOST /api/start-document| API
    UI -->|GET /api/status/:id| API
    UI -->|POST /api/approve| API
    API --> LangGraph
    LangGraph <--> DB
    RUN --> LangGraph
    RUN --> EV
```

### Pipeline Nodes

| Node | Description | LLM Calls |
|------|-------------|-----------|
| 🔍 **Gatherer** | **Research:** Generates sub-queries + concurrent DuckDuckGo/Tavily search. **Document (RAG):** PyMuPDF parser → chunking → ChromaDB vector store (`all-MiniLM-L6-v2`) → semantic retrieval of top-k context chunks | 1 |
| ✅ **Verifier** | Cross-checks claims against source chunks using semantic similarity + term overlap; flags `VERIFIED`, `WEAK_EVIDENCE`, `UNSUPPORTED` | 0 |
| ⏸ **Interrupt** | `interrupt_before=["writer"]` — pauses for human review in the UI | — |
| 📄 **Writer** | Composes executive summary + verified bullet points into Markdown | 1 |

---

## 🚀 Quickstart

### Option A — Local Python

```bash
# 1. Clone & enter directory
git clone <repo-url>
cd "multi-agent research assistant system"

# 2. Configure API keys
cp .env.example .env
# Edit .env — add GEMINI_API_KEY (free at https://aistudio.google.com/app/apikey)

# 3. Install backend
pip3 install -r requirements.txt

# 4. Start backend
python3 -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload

# 5. Start frontend (new terminal)
cd frontend && npm install && npm run dev
# → Open http://localhost:5173
```

### Option B — Docker Compose (single command)

```bash
cp .env.example .env   # fill in GEMINI_API_KEY
docker compose up --build
# → Frontend: http://localhost:3000
# → Backend:  http://localhost:8000
# → API docs: http://localhost:8000/docs
```

---

## 🧪 Evaluation Suite

```bash
# Run 4 benchmark cases in direct mode (free-tier safe, writer + judge only)
python3 evals/run_evals.py --limit 4 --mode direct

# Full 20-case benchmark (requires paid API key or patience with rate limits)
python3 evals/run_evals.py --limit 20 --mode direct

# Pipeline mode (runs full gatherer→verifier→writer per case)
python3 evals/run_evals.py --limit 4 --mode pipeline

# Document mode only
python3 evals/run_evals.py --limit 10 --filter document

# Disable throttling on paid keys
EVAL_DELAY_S=0 python3 evals/run_evals.py --limit 20
```

Results are saved to `evals/results.json` with per-case scores:

| Metric | Description |
|--------|-------------|
| **Groundedness** | Fraction of `final_report` atomic claims supported strictly by `raw_sources` |
| **Catch Rate** | Fraction of injected trap claims flagged `UNSUPPORTED`/`WEAK_EVIDENCE` |
| **Completeness** | Fraction of `expected_facts` accurately reflected in `final_report` |

---

## ☁️ Deploy to Azure Container Apps

> Scale-to-zero pricing — costs nothing when idle (great for student credits)

```bash
# Prerequisites
az login
az extension add --name containerapp --upgrade

# Set your keys and deploy
export GEMINI_API_KEY="AIzaSy..."
export TAVILY_API_KEY="tvly-..."        # optional
chmod +x deploy_azure.sh
./deploy_azure.sh
```

The script will output:
```
Frontend : https://researchmind-frontend.<hash>.eastus.azurecontainerapps.io
Backend  : https://researchmind-backend.<hash>.eastus.azurecontainerapps.io
API docs : https://researchmind-backend.<hash>.eastus.azurecontainerapps.io/docs
```

To tear down everything:
```bash
az group delete --name researchmind-rg --yes --no-wait
```

---

## 📁 Project Structure

```
multi-agent research assistant system/
│
├── backend/
│   ├── Dockerfile                 # Python 3.11-slim container
│   ├── config.py                  # pydantic-settings (LLM_PROVIDER, keys, models)
│   ├── main.py                    # FastAPI app with 7 endpoints + /api/health
│   ├── schemas.py                 # Pydantic request/response models
│   ├── graph/
│   │   ├── state.py               # ResearchState TypedDict
│   │   ├── nodes.py               # gatherer_node, verifier_node, writer_node
│   │   └── workflow.py            # StateGraph + interrupt_before=["writer"]
│   ├── tools/
│   │   ├── web_search.py          # Tavily concurrent search (mock fallback)
│   │   └── doc_parser.py          # PyMuPDF + RecursiveCharacterTextSplitter
│   ├── checkpoints/               # SQLite persistence (volume-mounted in Docker)
│   └── uploads/                   # Uploaded PDFs/TXTs (volume-mounted in Docker)
│
├── frontend/
│   ├── Dockerfile                 # Node 20 build → nginx:alpine serve
│   ├── nginx.conf                 # SPA fallback + /api/ reverse-proxy + 25MB upload
│   └── src/
│       ├── App.jsx                # Full Phase 3 UI (mode toggle, HITL panel, download)
│       ├── index.css              # Dark glassmorphism design system
│       └── utils.js               # renderMarkdown, formatDate, getStatusColor
│
├── evals/
│   ├── dataset.json               # 20 benchmark cases (10 research + 10 document)
│   ├── evaluator.py               # LLM-as-Judge: groundedness, catch rate, completeness
│   └── run_evals.py               # CLI runner (--limit, --filter, --mode direct|pipeline)
│
├── docker-compose.yml             # Local orchestration (backend:8000 + frontend:3000)
├── .dockerignore                  # Excludes node_modules, .env, *.db, uploads
├── deploy_azure.sh                # ACR build + ACA deploy script
├── requirements.txt               # Python dependencies
└── .env.example                   # API key template (copy to .env)
```

---

## 🔌 API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/health` | Health probe: provider, DB status, version |
| `POST` | `/api/start-research` | Start web research job → `ThreadStatusResponse` |
| `POST` | `/api/start-document` | Upload PDF/TXT → document analysis |
| `GET` | `/api/status/{thread_id}` | Poll thread state |
| `POST` | `/api/approve` | Submit HITL review → resumes writer |
| `GET` | `/api/threads` | List all thread IDs from SQLite |

**Legacy aliases** (backward compat): `POST /research`, `GET /research/{id}`, `GET /jobs`

### ThreadStatusResponse

```json
{
  "thread_id": "uuid",
  "mode": "research | document",
  "query_or_filename": "string",
  "status": "running | awaiting_approval | completed | failed",
  "plan": { "sub_queries": [...] },
  "raw_sources": [{ "source_id", "title", "url", "content" }],
  "extracted_findings": [{ "id", "claim", "source_id" }],
  "verification_report": [{ "id", "claim", "source_id", "status", "confidence", "reason" }],
  "final_report": "# Markdown report..."
}
```

---

## ⚙️ Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_PROVIDER` | `gemini` | `gemini` or `openai` |
| `GEMINI_API_KEY` | — | Free at [aistudio.google.com](https://aistudio.google.com/app/apikey) |
| `GEMINI_MODEL` | `gemini-2.5-flash-lite` | 1500 req/day free; swap for `gemini-2.5-flash` for better quality |
| `OPENAI_API_KEY` | — | Optional; only used when `LLM_PROVIDER=openai` |
| `OPENAI_MODEL` | `gpt-4o-mini` | OpenAI model name |
| `TAVILY_API_KEY` | — | Optional; falls back to mock search data |
| `EVAL_JUDGE_MODEL` | `gemini-2.5-flash-lite` | Model used for LLM-as-Judge evaluation |
| `EVAL_DELAY_S` | `13` | Seconds between judge LLM calls (set `0` on paid tier) |

---

## 🛠️ Development

```bash
# Backend tests
python3 -m pytest backend/test_api.py -v

# Frontend build check
cd frontend && npm run build

# Eval harness smoke test (mock LLM, no API calls)
python3 evals/run_evals.py --limit 2 --mode direct

# Verify docker compose config
docker compose config
```

---

## 🔒 Security Notes

- API keys are never logged or stored in the database
- Per-request key injection via `config["configurable"]` — no global `os.environ` mutation
- Docker secrets injected as Azure Container App secrets (not plain env vars in production)
- `.dockerignore` ensures `.env` is never baked into images

---

Built with ❤️ using LangGraph · FastAPI · React · Vite · nginx · Azure Container Apps
