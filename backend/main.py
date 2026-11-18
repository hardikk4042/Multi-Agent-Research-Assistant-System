"""
FastAPI server for the Multi-Agent Research Assistant.
"""

import os
import uuid
import asyncio
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

load_dotenv()

from backend.agents import run_research_pipeline

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Multi-Agent Research Assistant API",
    description="5-agent research system: Orchestrator → Web Searcher → Summarizer → Fact-Checker → Report Writer",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# In-memory job store
# ---------------------------------------------------------------------------
jobs: dict[str, dict] = {}


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
class ResearchRequest(BaseModel):
    topic: str
    openai_api_key: Optional[str] = None
    tavily_api_key: Optional[str] = None


class JobStatus(BaseModel):
    job_id: str
    status: str  # pending | running | completed | failed
    topic: str
    created_at: str
    completed_at: Optional[str] = None
    error: Optional[str] = None
    result: Optional[dict] = None


# ---------------------------------------------------------------------------
# Background runner
# ---------------------------------------------------------------------------
async def _run_job(job_id: str, topic: str, openai_key: Optional[str], tavily_key: Optional[str]):
    jobs[job_id]["status"] = "running"

    # Override env vars if user supplied keys
    if openai_key:
        os.environ["OPENAI_API_KEY"] = openai_key
        # Reset the cached client so it picks up the new key
        import backend.agents as ag
        ag._client = None
    if tavily_key:
        os.environ["TAVILY_API_KEY"] = tavily_key

    try:
        result = await run_research_pipeline(topic)
        jobs[job_id]["status"] = "completed"
        jobs[job_id]["result"] = result
        jobs[job_id]["completed_at"] = datetime.utcnow().isoformat()
    except Exception as e:
        jobs[job_id]["status"] = "failed"
        jobs[job_id]["error"] = str(e)
        jobs[job_id]["completed_at"] = datetime.utcnow().isoformat()
        print(f"[Job {job_id}] FAILED: {e}")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.get("/")
async def root():
    return {
        "message": "Multi-Agent Research Assistant API",
        "version": "1.0.0",
        "agents": ["Orchestrator", "WebSearcher", "Summarizer", "FactChecker", "ReportWriter"],
    }


@app.get("/health")
async def health():
    openai_ok = bool(os.getenv("OPENAI_API_KEY", "").startswith("sk-"))
    tavily_ok = bool(os.getenv("TAVILY_API_KEY", "") and not os.getenv("TAVILY_API_KEY", "").startswith("tvly-..."))
    return {
        "status": "ok",
        "openai_configured": openai_ok,
        "tavily_configured": tavily_ok,
        "active_jobs": len([j for j in jobs.values() if j["status"] == "running"]),
    }


@app.post("/research", response_model=dict)
async def start_research(req: ResearchRequest, background_tasks: BackgroundTasks):
    if not req.topic or len(req.topic.strip()) < 3:
        raise HTTPException(status_code=400, detail="Topic must be at least 3 characters.")

    job_id = str(uuid.uuid4())
    jobs[job_id] = {
        "job_id": job_id,
        "status": "pending",
        "topic": req.topic.strip(),
        "created_at": datetime.utcnow().isoformat(),
        "completed_at": None,
        "error": None,
        "result": None,
    }

    # Run in background so we can return the job_id immediately
    background_tasks.add_task(
        _run_job, job_id, req.topic.strip(), req.openai_api_key, req.tavily_api_key
    )

    return {"job_id": job_id, "status": "pending", "message": "Research pipeline started."}


@app.get("/research/{job_id}", response_model=dict)
async def get_job(job_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found.")
    return jobs[job_id]


@app.get("/jobs")
async def list_jobs():
    return [
        {
            "job_id": j["job_id"],
            "topic": j["topic"],
            "status": j["status"],
            "created_at": j["created_at"],
        }
        for j in sorted(jobs.values(), key=lambda x: x["created_at"], reverse=True)
    ]


@app.delete("/research/{job_id}")
async def delete_job(job_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found.")
    del jobs[job_id]
    return {"message": "Job deleted."}
