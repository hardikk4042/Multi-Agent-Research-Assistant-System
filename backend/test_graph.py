"""Smoke‑test for Phase 1.

Runs a sample topic through the graph, verifies that execution pauses
at the `writer` interrupt, persists the state in SQLite, then resumes
to produce the final Markdown report.
"""
import asyncio
import uuid
import os
import sys
from pathlib import Path

# Ensure the project root is on PYTHONPATH so we can import backend as a package
sys.path.append(os.getcwd())

from backend.graph.workflow import research_graph

async def main():
    # -------------------------------------------------
    # 1️⃣ Initialise a fresh state (research mode)
    # -------------------------------------------------
    state = {
        "thread_id": str(uuid.uuid4()),
        "mode": "research",                # switch to "document" to test PDF/TXT mode
        "query_or_filename": "quantum computing",
    }

    # -------------------------------------------------
    # 2️⃣ Run graph until the interrupt (i.e., BEFORE writer)
    # -------------------------------------------------
    partial = await research_graph.ainvoke(state, config={})
    print("\n--- AFTER GATHERER + VERIFIER (INTERRUPTED) ---")
    print("Verification report length:", len(partial.get("verification_report", [])))
    print("Has final_report?", "final_report" in partial)

    # -------------------------------------------------
    # 3️⃣ Verify checkpoint persisted
    # -------------------------------------------------
    db_path = Path("backend/checkpoints/state.db")
    if db_path.is_file():
        print("✅ Checkpoint DB created at", db_path)
    else:
        print("⚠️ Checkpoint DB NOT found!")

    # -------------------------------------------------
    # 4️⃣ Resume execution (run writer)
    # -------------------------------------------------
    final = await research_graph.ainvoke(partial, config={})
    print("\n--- FINAL REPORT (first 500 chars) ---")
    report = final.get("final_report", "No report generated")
    print(report[:500] + ("..." if len(report) > 500 else ""))

    # -------------------------------------------------
    # 5️⃣ Done
    # -------------------------------------------------

if __name__ == "__main__":
    asyncio.run(main())
