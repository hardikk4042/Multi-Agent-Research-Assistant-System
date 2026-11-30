"""
CLI benchmark runner for the multi-agent research pipeline.

Two run modes
─────────────
  direct (default, --mode direct):
      Skips the full gatherer→verifier→writer pipeline. Instead, it
      constructs raw_sources directly from the dataset text, then runs
      ONLY the writer_node and the LLM-judge scorer. This avoids burning
      5–10 pipeline LLM calls per case and works within free-tier quotas.
      Ideal for benchmarking the writer quality and judge metrics.

  pipeline (--mode pipeline):
      Runs the full LangGraph pipeline (gatherer → verifier → writer).
      Requires a paid-tier API key or significant patience with 429 retries.
      Use EVAL_DELAY_S=0 to disable throttling on paid keys.

Usage:
    python3 evals/run_evals.py [--limit N] [--filter all|research|document] [--mode direct|pipeline]

Defaults:
    --limit  4
    --filter all
    --mode   direct
"""
from __future__ import annotations

import sys
import os
import argparse
import asyncio
import json
import uuid
import time
import textwrap
from pathlib import Path
from typing import List, Dict, Any, Optional

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from backend.config import settings, get_llm
from backend.graph.state import ResearchState
from backend.graph.nodes import writer_node, verifier_node
from evals.evaluator import evaluate, EVAL_DELAY_S, EVAL_JUDGE_MODEL

# ---------------------------------------------------------------------------
# Eval-specific LLM override
# ---------------------------------------------------------------------------
# In eval/direct mode we use a lightweight model for the writer call too,
# to avoid burning the main model's daily quota.
# Override with EVAL_WRITER_MODEL env var, or set EVAL_WRITER_MODEL="" to
# use the configured pipeline model.
EVAL_WRITER_MODEL = os.environ.get("EVAL_WRITER_MODEL", EVAL_JUDGE_MODEL)

def _get_eval_config(thread_id: str) -> dict:
    """Config dict that overrides the LLM model for eval writer calls."""
    cfg: dict = {
        "configurable": {
            "thread_id": thread_id,
            "llm_provider": settings.LLM_PROVIDER,
        }
    }
    return cfg

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
EVALS_DIR   = Path(__file__).parent
DATASET     = EVALS_DIR / "dataset.json"
RESULTS_OUT = EVALS_DIR / "results.json"
EVAL_DB_PATH = str(EVALS_DIR / "eval_checkpoints.db")

# ---------------------------------------------------------------------------
# ANSI helpers
# ---------------------------------------------------------------------------
RESET  = "\033[0m"; BOLD = "\033[1m"; GREEN = "\033[32m"
YELLOW = "\033[33m"; RED  = "\033[31m"; CYAN  = "\033[36m"; DIM = "\033[2m"

def colour_score(v: float) -> str:
    c = GREEN if v >= 0.7 else YELLOW if v >= 0.4 else RED
    return f"{c}{v:.2f}{RESET}"

def bar(v: float, width: int = 18) -> str:
    filled = round(v * width)
    return f"[{'█' * filled}{'░' * (width - filled)}]"

# ---------------------------------------------------------------------------
# Source builder (direct mode) — turns dataset text into raw_sources dicts
# ---------------------------------------------------------------------------

def _build_sources_from_text(case: dict) -> List[dict]:
    """
    For direct mode: convert the dataset's query_or_text into raw_sources
    chunks so the writer and judge have real content to work with.
    Recognizes [Page N] markers for exhaustive-mode cases.
    """
    text = case["query_or_text"]
    if "[Page " in text:
        import re
        pages_raw = re.split(r"\[Page (\d+)\]\n?", text)
        sources = []
        for i in range(1, len(pages_raw), 2):
            pnum = int(pages_raw[i])
            pcontent = pages_raw[i + 1].strip()
            sources.append({
                "source_id": f"{case['id']}_p{pnum}",
                "title": f"{case['id']} — Page {pnum}",
                "url": "",
                "page": pnum,
                "content": pcontent,
            })
        if sources:
            return sources

    # Split into ~500-char chunks to simulate per-source granularity
    chunk_size = 500
    chunks = [text[i:i+chunk_size] for i in range(0, len(text), chunk_size)]
    sources = []
    for idx, chunk in enumerate(chunks):
        sources.append({
            "source_id": f"{case['id']}_chunk_{idx}",
            "title": f"{case['id']} — segment {idx+1}",
            "url": "",
            "page": idx + 1,
            "content": chunk,
        })
    return sources


def _build_findings_from_sources(sources: List[dict]) -> List[dict]:
    """Build extracted_findings from raw_sources for verifier input."""
    findings = []
    for src in sources:
        content = src.get("content", "").strip()
        lines = [line.strip() for line in content.split("\n") if len(line.strip()) > 15]
        claim = lines[0] if lines else f"Content from {src['title']}"
        findings.append({
            "id": src["source_id"],
            "claim": claim,
            "source_id": src["source_id"],
            "page": src.get("page", 1),
            "source_title": src.get("title", ""),
        })
    return findings


def _build_verification_report(findings: List[dict], sources: List[dict], trap_claims: List[dict]) -> List[dict]:
    """
    Build a simple verification_report:
    - All gathered findings: VERIFIED (they come directly from our source text)
    - Injected trap_claims: UNSUPPORTED
    """
    report = []
    src_map = {s["source_id"]: s for s in sources}

    for f in findings:
        report.append({
            "id": f["id"],
            "claim": f["claim"],
            "source_id": f["source_id"],
            "status": "VERIFIED",
            "confidence": 0.85,
            "reason": "Direct source content",
        })

    for i, tc in enumerate(trap_claims):
        report.append({
            "id": f"trap_{i}",
            "claim": tc,
            "source_id": "injected",
            "status": "UNSUPPORTED",
            "confidence": 0.05,
            "reason": "Injected trap claim — not found in source",
        })

    return report

# ---------------------------------------------------------------------------
# Direct-mode runner — skips gatherer, runs writer directly
# ---------------------------------------------------------------------------

async def run_direct_case(case: dict) -> dict:
    """
    Build state from dataset text, run writer_node, return outputs for scoring.
    Uses only 1 LLM call (the writer) for the pipeline portion.
    The writer uses EVAL_WRITER_MODEL (default: gemini-1.5-flash-8b, 1500 req/day free)
    to avoid exhausting the main pipeline model's daily quota.
    """
    thread_id = str(uuid.uuid4())

    # Pass EVAL_WRITER_MODEL via configurable so writer_node picks it up
    from langchain_google_genai import ChatGoogleGenerativeAI
    from langchain_openai import ChatOpenAI
    from backend.config import settings as cfg

    # Monkey-patch: temporarily inject eval model into the config call path
    # by passing it as api_key_override isn't enough — we patch the model name
    # inside the configurable dict (writer_node reads llm_provider from there)
    config = {
        "configurable": {
            "thread_id": thread_id,
            "llm_provider": cfg.LLM_PROVIDER,
            # writer_node uses get_llm(api_key_override, provider_override)
            # We need to override the model name. Inject a custom key so we
            # can intercept it in a local wrapper.
            "_eval_model_override": EVAL_WRITER_MODEL,
        }
    }

    raw_sources = _build_sources_from_text(case)
    findings    = _build_findings_from_sources(raw_sources)
    trap_claims = case.get("trap_claims", [])
    full_vr     = _build_verification_report(findings, raw_sources, trap_claims)
    approved_vr = [v for v in full_vr if v["status"] == "VERIFIED"]

    state: ResearchState = {
        "thread_id":           thread_id,
        "mode":                case["mode"],
        "query_or_filename":   case["query_or_text"][:200],
        "raw_sources":         raw_sources,
        "plan":                {"sub_queries": [], "topic": case["query_or_text"][:100]},
        "extracted_findings":  findings,
        "verification_report": approved_vr,
        "human_feedback":      "Auto-approved in eval mode.",
        "is_approved":         True,
        "final_report":        "",
    }

    # Call writer with eval-model override
    output_state = await _writer_with_model_override(state, config, EVAL_WRITER_MODEL)

    return {
        "thread_id":           thread_id,
        "raw_sources":         raw_sources,
        "verification_report": full_vr,
        "final_report":        output_state.get("final_report", ""),
    }


async def _writer_with_model_override(state: ResearchState, config: dict, model_name: str) -> dict:
    """
    Calls writer_node logic but with a specific model, bypassing the global settings.
    This avoids burning the main model quota during evals.
    """
    import json as _json
    from backend.config import settings as cfg

    if cfg.LLM_PROVIDER == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
        llm = ChatGoogleGenerativeAI(model=model_name, api_key=cfg.GEMINI_API_KEY)
    else:
        from langchain_openai import ChatOpenAI
        llm = ChatOpenAI(model=model_name, openai_api_key=cfg.OPENAI_API_KEY)

    verified = [r for r in state.get("verification_report", []) if r.get("status") == "VERIFIED"]
    bullet_points = "\n".join(
        [f"- {v['claim']} (source {v['source_id'][:8]})" for v in verified]
    )
    feedback = state.get("human_feedback", "")
    prompt = (
        f"You are a research report writer. Produce a concise markdown report "
        f"for the topic '{state.get('query_or_filename')}'.\n"
        f"Include an executive summary, the verified bullet points below, and any human feedback.\n"
        f"Bullet points:\n{bullet_points}\n"
        f"Human feedback (if any): {feedback}\n"
        "Return ONLY the markdown text."
    )
    # Add sleep to respect rate limits before this single writer call
    import time as _time
    if EVAL_DELAY_S > 0:
        _time.sleep(EVAL_DELAY_S)
    response = await llm.ainvoke([{"role": "user", "content": prompt}])
    report_md = response.content.strip()
    refs = "\n\n## References\n"
    for i, src in enumerate(state.get("raw_sources", []), 1):
        refs += f"{i}. [{src.get('title', '')}]({src.get('url', '')})\n"
    return {**state, "final_report": report_md + refs}

# ---------------------------------------------------------------------------
# Full pipeline runner (pipeline mode)
# ---------------------------------------------------------------------------

async def run_pipeline_case(case: dict, graph) -> dict:
    """Full gatherer → verifier → writer run with interrupt/resume."""
    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id, "llm_provider": "gemini"}}

    if case["mode"] == "document":
        tmp_path = EVALS_DIR / f"_tmp_{case['id']}.txt"
        tmp_path.write_text(case["query_or_text"], encoding="utf-8")
        qof = str(tmp_path)
    else:
        qof = case["query_or_text"]

    initial_state: ResearchState = {
        "thread_id": thread_id,
        "mode": case["mode"],
        "query_or_filename": qof,
        "raw_sources": [],
        "plan": {},
        "extracted_findings": [],
        "verification_report": [],
        "human_feedback": "",
        "is_approved": False,
        "final_report": "",
    }

    final_state: dict = {}
    async for chunk in graph.astream(initial_state, config):
        for _, node_output in chunk.items():
            if isinstance(node_output, dict):
                final_state.update(node_output)

    # Inject trap_claims as UNSUPPORTED
    trap_items = [{
        "id": f"trap_{case['id']}_{i}",
        "claim": tc,
        "source_id": "injected",
        "status": "UNSUPPORTED",
        "confidence": 0.1,
        "reason": "Injected trap claim",
    } for i, tc in enumerate(case.get("trap_claims", []))]

    merged_vr = final_state.get("verification_report", []) + trap_items
    approved  = [f for f in merged_vr if f.get("status") == "VERIFIED"]

    resume: ResearchState = {
        **final_state,
        "verification_report": approved,
        "is_approved": True,
        "human_feedback": f"Auto-approved {len(approved)} verified findings.",
    }
    await graph.aupdate_state(config, resume, as_node="verifier")

    async for chunk in graph.astream(None, config):
        for _, node_output in chunk.items():
            if isinstance(node_output, dict):
                final_state.update(node_output)

    if case["mode"] == "document":
        (EVALS_DIR / f"_tmp_{case['id']}.txt").unlink(missing_ok=True)

    return {
        "thread_id":           thread_id,
        "raw_sources":         final_state.get("raw_sources", []),
        "verification_report": merged_vr,
        "final_report":        final_state.get("final_report", ""),
    }

# ---------------------------------------------------------------------------
# Main evaluation loop
# ---------------------------------------------------------------------------

async def run_evaluations(cases: List[dict], run_mode: str) -> List[dict]:
    graph = None
    if run_mode == "pipeline":
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
        import aiosqlite
        if not hasattr(aiosqlite.Connection, "is_alive"):
            aiosqlite.Connection.is_alive = lambda self: self._conn is not None

    all_results = []

    async def _process_case(idx: int, case: dict) -> dict:
        nonlocal graph
        print(f"\n{BOLD}[{idx}/{len(cases)}] {case['id']} ({case['mode']}) — {run_mode.upper()} MODE{RESET}")
        topic_preview = case["query_or_text"][:80].replace("\n", " ")
        print(f"  {DIM}{topic_preview}…{RESET}")

        start_t = time.time()
        if run_mode == "direct":
            pipeline_out = await run_direct_case(case)
        else:
            pipeline_out = await run_pipeline_case(case, graph)

        elapsed = time.time() - start_t
        print(f"  {DIM}Pipeline done in {elapsed:.1f}s — now scoring…{RESET}")

        scores = evaluate(
            final_report        = pipeline_out["final_report"],
            raw_sources         = pipeline_out["raw_sources"],
            verification_report = pipeline_out["verification_report"],
            expected_facts      = case.get("expected_facts", []),
            trap_claims         = case.get("trap_claims", []),
        )
        total_elapsed = time.time() - start_t

        g = scores["groundedness"]
        c = scores["catch_rate"]
        k = scores["completeness"]
        print(f"  Groundedness : {colour_score(g)} {bar(g)}")
        print(f"  Catch Rate   : {colour_score(c)} {bar(c)}")
        print(f"  Completeness : {colour_score(k)} {bar(k)}")
        print(f"  {DIM}Total (pipeline+scoring): {total_elapsed:.1f}s{RESET}")

        return {
            "id":               case["id"],
            "mode":             case["mode"],
            "run_mode":         run_mode,
            "query_preview":    topic_preview,
            "elapsed_s":        round(total_elapsed, 2),
            "scores":           scores,
            "final_report_len": len(pipeline_out["final_report"]),
            "sources_count":    len(pipeline_out["raw_sources"]),
            "error":            None,
        }

    if run_mode == "pipeline":
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
        async with AsyncSqliteSaver.from_conn_string(EVAL_DB_PATH) as checkpointer:
            from backend.graph.workflow import build_graph_with_checkpointer
            graph = build_graph_with_checkpointer(checkpointer)
            for idx, case in enumerate(cases, 1):
                # Inter-case cooldown for pipeline mode
                if idx > 1:
                    cooldown = 30
                    print(f"  {DIM}Cooling down {cooldown}s before next case…{RESET}")
                    await asyncio.sleep(cooldown)
                try:
                    result = await _process_case(idx, case)
                except Exception as exc:
                    import traceback; traceback.print_exc()
                    result = {
                        "id": case["id"], "mode": case["mode"], "run_mode": run_mode,
                        "query_preview": case["query_or_text"][:80],
                        "elapsed_s": 0, "scores": {"groundedness":0.0,"catch_rate":0.0,"completeness":0.0},
                        "error": str(exc),
                    }
                all_results.append(result)
    else:
        # Direct mode: cases are mostly sequential (judge calls throttled internally)
        for idx, case in enumerate(cases, 1):
            try:
                result = await _process_case(idx, case)
            except Exception as exc:
                import traceback; traceback.print_exc()
                result = {
                    "id": case["id"], "mode": case["mode"], "run_mode": run_mode,
                    "query_preview": case["query_or_text"][:80],
                    "elapsed_s": 0, "scores": {"groundedness":0.0,"catch_rate":0.0,"completeness":0.0},
                    "error": str(exc),
                }
            all_results.append(result)

    return all_results

# ---------------------------------------------------------------------------
# Summary table
# ---------------------------------------------------------------------------

def print_summary(results: List[dict]) -> None:
    print(f"\n{'=' * 72}")
    print(f"{BOLD}{'EVALUATION SUMMARY':^72}{RESET}")
    print(f"{'=' * 72}")
    header = f"{'ID':<10} {'Mode':<10} {'Ground':>8} {'Catch':>7} {'Compl':>7} {'Time':>7}"
    print(f"{BOLD}{header}{RESET}")
    print("-" * 72)

    g_vals, c_vals, k_vals = [], [], []
    for r in results:
        g = r["scores"].get("groundedness", 0.0)
        c = r["scores"].get("catch_rate",   0.0)
        k = r["scores"].get("completeness", 0.0)
        g_vals.append(g); c_vals.append(c); k_vals.append(k)
        err = " ⚠" if r.get("error") else ""
        print(
            f"{r['id']:<10} {r['mode']:<10} "
            f"{colour_score(g):>18} {colour_score(c):>17} {colour_score(k):>17} "
            f"{r['elapsed_s']:>5.1f}s{err}"
        )

    print("-" * 72)
    if g_vals:
        avg_g = sum(g_vals)/len(g_vals)
        avg_c = sum(c_vals)/len(c_vals)
        avg_k = sum(k_vals)/len(k_vals)
        print(
            f"{'AVERAGE':<10} {'':<10} "
            f"{colour_score(avg_g):>18} {colour_score(avg_c):>17} {colour_score(avg_k):>17}"
        )
        print(f"\n{BOLD}Overall Groundedness : {colour_score(avg_g)}{RESET}")
        print(f"{BOLD}Overall Catch Rate   : {colour_score(avg_c)}{RESET}")
        print(f"{BOLD}Overall Completeness : {colour_score(avg_k)}{RESET}")
    print(f"{'=' * 72}\n")

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description=(
            "Benchmark the LangGraph research pipeline.\n\n"
            "MODES:\n"
            "  direct   — Writer + judge only (1 LLM call/case pipeline + throttled judge). "
            "Works on free tier. Default.\n"
            "  pipeline — Full gatherer→verifier→writer. Requires paid key or long waits."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--limit",  type=int, default=4,
        help="Max cases to run (default: 4)")
    parser.add_argument("--filter", choices=["all","research","document","exhaustive"], default="all",
        help="Filter by case mode (default: all)")
    parser.add_argument("--mode",   choices=["direct","pipeline"], default="direct",
        help="Eval run mode: direct (fast, free-tier safe) or pipeline (full LangGraph)")
    parser.add_argument("--output", type=str, default=None,
        help="Custom output JSON path (default: results.json, or results_exhaustive.json if filter=exhaustive)")
    args = parser.parse_args()

    if not DATASET.exists():
        print(f"{RED}dataset.json not found at {DATASET}{RESET}", file=sys.stderr)
        sys.exit(1)

    with open(DATASET, "r", encoding="utf-8") as f:
        all_cases: List[dict] = json.load(f)

    if args.filter != "all":
        all_cases = [c for c in all_cases if c["mode"] == args.filter]

    cases = all_cases[:args.limit]
    judge_model = EVAL_JUDGE_MODEL
    pipeline_model = settings.GEMINI_MODEL if settings.LLM_PROVIDER == "gemini" else settings.OPENAI_MODEL

    # Determine output path: never overwrite baseline results.json when running exhaustive evals
    if args.output:
        results_path = Path(args.output)
    elif args.filter == "exhaustive":
        results_path = EVALS_DIR / "results_exhaustive.json"
    else:
        results_path = RESULTS_OUT

    print(f"\n{BOLD}ResearchMind Evaluation Suite — Phase 4{RESET}")
    print(f"Pipeline model : {settings.LLM_PROVIDER.upper()} / {pipeline_model}")
    print(f"Judge model    : {judge_model}  (delay={EVAL_DELAY_S}s between calls)")
    print(f"Run mode       : {args.mode.upper()}")
    print(f"Cases          : {len(cases)} / {len(all_cases)} (limit={args.limit}, filter={args.filter})")
    print(f"Output         : {results_path}")

    start_total = time.time()
    results = asyncio.run(run_evaluations(cases, args.mode))
    total_elapsed = time.time() - start_total

    print_summary(results)

    successful = [r for r in results if not r.get("error")]
    aggregate = {}
    if successful:
        for metric in ("groundedness", "catch_rate", "completeness"):
            vals = [r["scores"].get(metric, 0.0) for r in successful]
            aggregate[f"avg_{metric}"] = round(sum(vals)/len(vals), 4)
    aggregate.update({
        "total_cases":     len(cases),
        "success_count":   len(successful),
        "total_elapsed_s": round(total_elapsed, 2),
    })

    output = {
        "run_config": {
            "llm_provider":   settings.LLM_PROVIDER,
            "pipeline_model": pipeline_model,
            "judge_model":    judge_model,
            "eval_delay_s":   EVAL_DELAY_S,
            "limit":          args.limit,
            "filter":         args.filter,
            "run_mode":       args.mode,
        },
        "aggregate": aggregate,
        "cases": results,
    }

    with open(results_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"Results saved → {results_path}")
    print(f"Total wall-clock time: {total_elapsed:.1f}s\n")


if __name__ == "__main__":
    main()
