"""
Phase 2 API verification test.
Tests all 4 key endpoints using FastAPI's TestClient.
Run from project root:
    python3 backend/test_api.py
"""
from __future__ import annotations

import io
import os
import sys

sys.path.insert(0, os.getcwd())

from fastapi.testclient import TestClient
from backend.main import app

PASS = "✅"
FAIL = "❌"


def run_all_tests():
    # Use TestClient as a context manager so lifespan (AsyncSqliteSaver) starts up
    with TestClient(app, raise_server_exceptions=True) as client:

        # ------------------------------------------------------------------ #
        # Test 1 — POST /api/start-research
        # ------------------------------------------------------------------ #
        print("\n[1] POST /api/start-research")
        resp = client.post("/api/start-research", json={"topic": "quantum computing"})
        assert resp.status_code == 200, f"{FAIL} Expected 200, got {resp.status_code}: {resp.text}"
        data = resp.json()
        assert data["status"] == "awaiting_approval", (
            f"{FAIL} Expected 'awaiting_approval', got {data['status']}"
        )
        assert len(data["verification_report"]) > 0, f"{FAIL} verification_report is empty"
        thread_id = data["thread_id"]
        print(f"  {PASS} status=awaiting_approval, {len(data['verification_report'])} findings verified")

        # ------------------------------------------------------------------ #
        # Test 2 — GET /api/status/{thread_id}
        # ------------------------------------------------------------------ #
        print(f"\n[2] GET /api/status/{thread_id}")
        resp = client.get(f"/api/status/{thread_id}")
        assert resp.status_code == 200, f"{FAIL} Expected 200, got {resp.status_code}: {resp.text}"
        status_data = resp.json()
        assert status_data["thread_id"] == thread_id, f"{FAIL} thread_id mismatch"
        assert status_data["status"] == "awaiting_approval", (
            f"{FAIL} Expected awaiting_approval, got {status_data['status']}"
        )
        print(f"  {PASS} State reloaded from SQLite correctly, status={status_data['status']}")

        # ------------------------------------------------------------------ #
        # Test 3 — POST /api/approve
        # ------------------------------------------------------------------ #
        print(f"\n[3] POST /api/approve (with edited claim + reviewer note)")
        verification_report = status_data["verification_report"]
        edited = [{**f, "claim": f"[Edited] {f['claim']}"} for f in verification_report]
        payload = {
            "thread_id": thread_id,
            "edited_findings": edited,
            "reviewer_notes": "Looks good — approved by human reviewer.",
            "is_approved": True,
        }
        resp = client.post("/api/approve", json=payload)
        assert resp.status_code == 200, f"{FAIL} Expected 200, got {resp.status_code}: {resp.text}"
        approve_data = resp.json()
        assert approve_data["status"] == "completed", (
            f"{FAIL} Expected 'completed', got {approve_data['status']}"
        )
        assert approve_data["final_report"], f"{FAIL} final_report is empty"
        print(f"  {PASS} writer_node resumed, final_report generated ({len(approve_data['final_report'])} chars)")

        # ------------------------------------------------------------------ #
        # Test 4 — POST /api/start-document
        # ------------------------------------------------------------------ #
        print("\n[4] POST /api/start-document (sample .txt)")
        sample_text = (
            b"Quantum computing uses quantum bits (qubits) to process information "
            b"exponentially faster than classical computers."
        )
        file_obj = io.BytesIO(sample_text)
        resp = client.post(
            "/api/start-document",
            files={"file": ("sample.txt", file_obj, "text/plain")},
            data={"api_key": "", "llm_provider": "", "tavily_api_key": ""},
        )
        assert resp.status_code == 200, f"{FAIL} Expected 200, got {resp.status_code}: {resp.text}"
        doc_data = resp.json()
        assert doc_data["mode"] == "document", f"{FAIL} Expected mode='document', got {doc_data['mode']}"
        assert doc_data["status"] == "awaiting_approval", (
            f"{FAIL} Expected awaiting_approval, got {doc_data['status']}"
        )
        assert len(doc_data["extracted_findings"]) > 0, f"{FAIL} No findings extracted from document"
        print(
            f"  {PASS} Document mode paused at writer interrupt, "
            f"{len(doc_data['extracted_findings'])} findings extracted"
        )


if __name__ == "__main__":
    print("=" * 55)
    print("  Phase 2 — API Endpoint Verification Tests")
    print("=" * 55)
    try:
        run_all_tests()
        print("\n" + "=" * 55)
        print("  ✅ All 4 tests PASSED — Phase 2 complete!")
        print("=" * 55)
    except AssertionError as e:
        print(f"\n{e}")
        sys.exit(1)
