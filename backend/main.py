"""FastAPI server — Phase 2.
Patches aiosqlite.Connection.is_alive for compatibility with langgraph-checkpoint-sqlite 2.x
on aiosqlite 0.22.x, then uses AsyncSqliteSaver normally.
"""
from __future__ import annotations

import asyncio
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict

# ── Compatibility patch ──────────────────────────────────────────────────────
import aiosqlite as _aio
if not hasattr(_aio.Connection, "is_alive"):
    def _is_alive(self) -> bool:
        return self._conn is not None
    _aio.Connection.is_alive = _is_alive
# ─────────────────────────────────────────────────────────────────────────────

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

load_dotenv()

import backend.graph.workflow as _wf
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from backend.graph.workflow import build_graph_with_checkpointer, DB_PATH
from backend.graph.exhaustive_workflow import build_exhaustive_graph
from backend.schemas import ApproveRequest, ResearchRequest, ThreadStatusResponse

UPLOADS_DIR = Path("backend/uploads")
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

# Module-level handle for the exhaustive graph (set in lifespan)
exhaustive_graph = None


# ---------------------------------------------------------------------------
# Lifespan: open async SQLite connection once at startup
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    global exhaustive_graph
    async with AsyncSqliteSaver.from_conn_string(DB_PATH) as checkpointer:
        _wf.research_graph = build_graph_with_checkpointer(checkpointer)
        exhaustive_graph = build_exhaustive_graph(checkpointer)
        yield
    _wf.research_graph = None
    exhaustive_graph = None


app = FastAPI(
    title="Multi-Agent Research Assistant API",
    description="LangGraph 5-agent pipeline with SQLite persistence and HITL.",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_graph():
    if _wf.research_graph is None:
        raise RuntimeError("Graph not initialised")
    return _wf.research_graph


def _get_exhaustive_graph():
    global exhaustive_graph
    if exhaustive_graph is None:
        raise RuntimeError("Exhaustive graph not initialised")
    return exhaustive_graph


def _snap_to_response(thread_id: str, snapshot) -> Dict:
    vals = snapshot.values if snapshot else {}
    next_nodes = list(snapshot.next) if snapshot and snapshot.next else []

    if "writer" in next_nodes:
        status = "awaiting_approval"
    elif vals.get("final_report"):
        status = "completed"
    elif vals:
        status = "running"
    else:
        status = "running"

    return {
        "thread_id": thread_id,
        "mode": vals.get("mode", "research"),
        "query_or_filename": vals.get("query_or_filename", ""),
        "status": status,
        "plan": vals.get("plan"),
        "raw_sources": vals.get("raw_sources", []),
        "extracted_findings": vals.get("extracted_findings", []),
        "verification_report": vals.get("verification_report", []),
        "final_report": vals.get("final_report"),
        "rag_enabled": vals.get("rag_enabled", False),
        "rag_chunk_count": vals.get("rag_chunk_count", 0),
        # Exhaustive-mode extras (None for research/RAG threads)
        "doc_mode": vals.get("doc_mode", "rag"),
        "coverage_report": vals.get("coverage_report"),
        "citation_facts": vals.get("citation_facts"),
        "unverified_facts": vals.get("unverified_facts"),
    }


def _make_config(thread_id: str, api_key: str | None = None,
                 llm_provider: str | None = None,
                 tavily_api_key: str | None = None) -> Dict:
    cfg: Dict = {"thread_id": thread_id}
    if api_key:
        cfg["api_key"] = api_key
    if llm_provider:
        cfg["llm_provider"] = llm_provider
    if tavily_api_key:
        cfg["tavily_api_key"] = tavily_api_key
    return {"configurable": cfg}


# ---------------------------------------------------------------------------
# Root / health
# ---------------------------------------------------------------------------

@app.get("/")
async def root():
    return {
        "message": "Multi-Agent Research Assistant API v2",
        "version": "2.0.0",
        "agents": ["gatherer", "verifier", "writer"],
    }


@app.get("/health")
@app.get("/api/health")
async def health():
    """Health probe used by Docker HEALTHCHECK and Azure Container Apps."""
    from backend.config import settings
    provider = settings.LLM_PROVIDER
    gemini_ok = bool(settings.GEMINI_API_KEY and len(settings.GEMINI_API_KEY) > 10)
    openai_ok = bool(settings.OPENAI_API_KEY and settings.OPENAI_API_KEY.startswith("sk-"))
    db_ok = Path(DB_PATH).parent.exists()
    return {
        "status": "ok",
        "llm_provider": provider,
        "gemini_configured": gemini_ok,
        "openai_configured": openai_ok,
        "checkpoint_db_ready": db_ok,
        "version": "2.0.0",
    }


# ---------------------------------------------------------------------------
# POST /api/start-research
# ---------------------------------------------------------------------------

async def _run_research(thread_id: str, topic: str, api_key: str | None,
                        llm_provider: str | None, tavily_api_key: str | None) -> Dict:
    graph = _get_graph()
    initial_state = {
        "thread_id": thread_id,
        "mode": "research",
        "query_or_filename": topic,
        "raw_sources": [],
        "extracted_findings": [],
        "verification_report": [],
        "human_feedback": "",
        "is_approved": False,
        "final_report": None,
    }
    config = _make_config(thread_id, api_key, llm_provider, tavily_api_key)
    await graph.ainvoke(initial_state, config)
    snapshot = await graph.aget_state(config)
    return _snap_to_response(thread_id, snapshot)


@app.post("/api/start-research", response_model=ThreadStatusResponse)
async def start_research(req: ResearchRequest):
    thread_id = str(uuid.uuid4())
    return await _run_research(thread_id, req.topic, req.api_key, req.llm_provider, req.tavily_api_key)


@app.post("/research", response_model=dict)
async def legacy_start_research(req: ResearchRequest):
    thread_id = str(uuid.uuid4())
    result = await _run_research(thread_id, req.topic, req.api_key, req.llm_provider, req.tavily_api_key)
    return {"job_id": thread_id, **result}


# ---------------------------------------------------------------------------
# POST /api/start-document
# ---------------------------------------------------------------------------

@app.post("/api/start-document", response_model=ThreadStatusResponse)
async def start_document(
    file: UploadFile = File(...),
    doc_mode: str = Form(default="rag"),
    api_key: str = Form(default=""),
    llm_provider: str = Form(default=""),
    tavily_api_key: str = Form(default=""),
):
    ext = Path(file.filename).suffix.lower()
    if ext not in {".pdf", ".txt", ".md"}:
        raise HTTPException(status_code=400, detail="Only .pdf, .txt, and .md files are supported.")

    thread_id = str(uuid.uuid4())
    dest = UPLOADS_DIR / f"{thread_id}_{file.filename}"
    contents = await file.read()

    # Enforce 50 MB limit
    if len(contents) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds the 50 MB upload limit.")

    dest.write_bytes(contents)
    config = _make_config(thread_id, api_key or None, llm_provider or None, tavily_api_key or None)

    # ── Exhaustive mode ───────────────────────────────────────────────────────
    if doc_mode == "exhaustive":
        if ext != ".pdf":
            raise HTTPException(status_code=400, detail="Exhaustive review requires a PDF file.")
        graph = _get_exhaustive_graph()
        initial_state = {
            "thread_id": thread_id,
            "mode": "exhaustive",
            "doc_mode": "exhaustive",
            "query_or_filename": str(dest),
            "pages": [],
            "scanned_pages": [],
            "sections": [],
            "raw_facts": [],
            "failed_sections": [],
            "citation_facts": [],
            "coverage_report": None,
            "human_feedback": "",
            "is_approved": False,
            "final_report": None,
        }
        await graph.ainvoke(initial_state, config)
        snapshot = await graph.aget_state(config)
        return _snap_to_response(thread_id, snapshot)

    # ── Default RAG / sentence-extraction mode (unchanged) ───────────────────
    graph = _get_graph()
    initial_state = {
        "thread_id": thread_id,
        "mode": "document",
        "doc_mode": "rag",
        "query_or_filename": str(dest),
        "raw_sources": [],
        "extracted_findings": [],
        "verification_report": [],
        "human_feedback": "",
        "is_approved": False,
        "final_report": None,
    }
    await graph.ainvoke(initial_state, config)
    snapshot = await graph.aget_state(config)
    return _snap_to_response(thread_id, snapshot)


# ---------------------------------------------------------------------------
# GET /api/status/{thread_id}
# ---------------------------------------------------------------------------

@app.get("/api/status/{thread_id}", response_model=ThreadStatusResponse)
async def get_status(thread_id: str):
    config = _make_config(thread_id)
    graph = _get_graph()
    snapshot = await graph.aget_state(config)
    if not snapshot or not snapshot.values:
        graph = _get_exhaustive_graph()
        snapshot = await graph.aget_state(config)
    elif snapshot.values.get("mode") == "exhaustive" or snapshot.values.get("doc_mode") == "exhaustive":
        graph = _get_exhaustive_graph()
        snapshot = await graph.aget_state(config)

    if not snapshot or not snapshot.values:
        raise HTTPException(status_code=404, detail="Thread not found.")
    return _snap_to_response(thread_id, snapshot)


@app.get("/research/{thread_id}", response_model=dict)
async def legacy_get_status(thread_id: str):
    config = _make_config(thread_id)
    graph = _get_graph()
    snapshot = await graph.aget_state(config)
    if not snapshot or not snapshot.values:
        graph = _get_exhaustive_graph()
        snapshot = await graph.aget_state(config)
    elif snapshot.values.get("mode") == "exhaustive" or snapshot.values.get("doc_mode") == "exhaustive":
        graph = _get_exhaustive_graph()
        snapshot = await graph.aget_state(config)

    if not snapshot or not snapshot.values:
        raise HTTPException(status_code=404, detail="Thread not found.")
    return _snap_to_response(thread_id, snapshot)


# ---------------------------------------------------------------------------
# POST /api/approve
# ---------------------------------------------------------------------------

@app.post("/api/approve", response_model=ThreadStatusResponse)
async def approve(req: ApproveRequest):
    config = _make_config(req.thread_id)

    # Determine which graph owns this thread
    graph = _get_graph()
    snapshot = await graph.aget_state(config)
    if not snapshot or not snapshot.values:
        graph = _get_exhaustive_graph()
        snapshot = await graph.aget_state(config)
    elif snapshot.values.get("mode") == "exhaustive" or snapshot.values.get("doc_mode") == "exhaustive":
        graph = _get_exhaustive_graph()
        snapshot = await graph.aget_state(config)

    if not snapshot or not snapshot.values:
        raise HTTPException(status_code=404, detail="Thread not found.")

    update: Dict = {
        "human_feedback": req.reviewer_notes,
        "is_approved": req.is_approved,
    }
    if req.edited_findings is not None:
        update["extracted_findings"] = req.edited_findings
        sources_by_id = {s["source_id"]: s for s in snapshot.values.get("raw_sources", [])}
        new_report = []
        for f in req.edited_findings:
            src = sources_by_id.get(f.get("source_id", ""), {})
            content = src.get("content", "").lower()
            claim = f.get("claim", "").lower()
            # For exhaustive mode, trust the existing citation_status
            citation_status = f.get("citation_status", "")
            if citation_status in ("verified", "verified_page_corrected", "verified_fuzzy"):
                vstatus = "VERIFIED"
                conf = {"verified": 0.95, "verified_page_corrected": 0.88, "verified_fuzzy": 0.75}.get(citation_status, 0.80)
                reason = f.get("reason", "Citation verified in source document.")
            else:
                vstatus = "VERIFIED" if claim in content else "WEAK_EVIDENCE"
                conf = 0.9 if vstatus == "VERIFIED" else 0.5
                reason = "Exact match in source" if vstatus == "VERIFIED" else "Claim not directly found in source"
            new_report.append({
                "id": f.get("id", ""),
                "claim": f.get("claim", ""),
                "source_id": f.get("source_id", ""),
                "source_title": f.get("source_title", ""),
                "page": f.get("page"),
                "quote": f.get("quote", ""),
                "citation_status": citation_status,
                "status": vstatus,
                "confidence": conf,
                "reason": reason,
            })
        update["verification_report"] = new_report

    await graph.aupdate_state(config, update)
    await graph.ainvoke(None, config)
    snapshot = await graph.aget_state(config)
    return _snap_to_response(req.thread_id, snapshot)


# ---------------------------------------------------------------------------
# GET /api/threads
# ---------------------------------------------------------------------------

@app.get("/api/threads")
async def list_threads():
    try:
        import aiosqlite
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute(
                "SELECT DISTINCT thread_id FROM checkpoints ORDER BY rowid DESC"
            ) as cur:
                rows = await cur.fetchall()
        return [{"thread_id": r[0]} for r in rows]
    except Exception:
        return []


@app.get("/jobs")
async def legacy_list_jobs():
    return await list_threads()
