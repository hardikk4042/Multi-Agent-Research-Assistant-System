# 🔬 ResearchMind — Multi-Agent AI Research Assistant

A full-stack system where **5 specialized AI agents** collaborate to research any topic and produce a polished, fact-checked report.

```
Orchestrator → Web Searcher → Summarizer → Fact-Checker → Report Writer
```

---

## 🖼️ Overview

ResearchMind orchestrates a pipeline of 5 GPT-4o-powered agents:

| Agent | Role |
|---|---|
| 🧠 **Orchestrator** | Analyses the topic, creates a research plan with sub-queries |
| 🔍 **Web Searcher** | Executes parallel web searches via Tavily API |
| 📝 **Summarizer** | Synthesises raw results into structured findings & themes |
| ✅ **Fact-Checker** | Verifies findings, scores confidence (0–100%), flags biases |
| 📄 **Report Writer** | Writes a polished Markdown research report |

---

## 🚀 Quick Start

### 1. Set Up API Keys

```bash
cp .env.example .env
```

Edit `.env` and add your keys:
```
OPENAI_API_KEY=sk-...         # Required
TAVILY_API_KEY=tvly-...       # Optional (falls back to mock data)
OPENAI_MODEL=gpt-4o-mini      # Optional (default: gpt-4o-mini)
```

> **Get keys:**  
> - OpenAI: https://platform.openai.com/api-keys  
> - Tavily (free tier): https://app.tavily.com

### 2. Start the Backend

```bash
python3 -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

### 3. Start the Frontend

```bash
cd frontend
npm install   # first time only
npm run dev
```

### 4. Open the App

Visit → **http://localhost:5173**

---

## 📁 Project Structure

```
multi-agent research assistant system/
│
├── backend/
│   ├── __init__.py
│   ├── agents.py          # All 5 agent definitions + pipeline
│   └── main.py            # FastAPI server with job queue
│
├── frontend/
│   ├── src/
│   │   ├── App.jsx        # Main React application
│   │   ├── utils.js       # Markdown renderer, helpers
│   │   ├── index.css      # Complete design system
│   │   └── main.jsx       # React entry point
│   ├── index.html
│   └── package.json
│
├── .env.example           # API key template
└── README.md
```

---

## 🎨 UI Features

- **Dark glassmorphism design** with purple/indigo gradient accents
- **5 Agent Pipeline Cards** with live status (idle → working → complete)
- **5 Results Tabs:**
  - 🧠 **Research Plan** — Sub-queries, angles, aspects, planned sections
  - 📝 **Findings** — Executive summary, key findings, themes, stats
  - ✅ **Fact-Check** — Confidence ring chart, verified findings, bias analysis
  - 🌐 **Sources** — Clickable source cards with domain info
  - 📄 **Full Report** — Copy-able Markdown report
- **Recent Research sidebar** — Browse and reload past jobs
- **API key configuration** — Enter keys directly in the UI

---

## 🔌 API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Check API key configuration |
| `POST` | `/research` | Start a new research job |
| `GET` | `/research/{job_id}` | Poll job status and results |
| `GET` | `/jobs` | List all jobs |
| `DELETE` | `/research/{job_id}` | Delete a job |

### Example: Start Research

```bash
curl -X POST http://localhost:8000/research \
  -H "Content-Type: application/json" \
  -d '{"topic": "The impact of large language models on scientific discovery"}'
```

---

## ⚙️ Configuration

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | — | **Required.** Your OpenAI API key |
| `TAVILY_API_KEY` | — | Optional. Web search (free tier available) |
| `OPENAI_MODEL` | `gpt-4o-mini` | GPT model (use `gpt-4o` for best quality) |

> **No Tavily key?** The system uses mock search data so you can still test the full pipeline.

---

## 💡 Tips

- **Cost:** `gpt-4o-mini` (~$0.01–0.05 per research job) vs `gpt-4o` (~$0.10–0.30)
- **Speed:** The full pipeline takes ~30–90 seconds depending on model and topic complexity
- **Quality:** Set `OPENAI_MODEL=gpt-4o` for significantly better reports
