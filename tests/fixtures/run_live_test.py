"""End-to-end runner for exhaustive review verification against real Gemini.

1. Uploads tests/fixtures/exhaustive_test_report.pdf with doc_mode="exhaustive".
2. Polls /api/status/{thread_id} until status == "awaiting_approval".
3. Saves output to tests/fixtures/run_output.json.
4. Approves the checkpoint via POST /api/approve.
5. Polls until status == "completed".
6. Saves approved output to tests/fixtures/run_output_approved.json.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
import urllib.request
import urllib.parse

API_BASE = "http://localhost:8000"
FIXTURES_DIR = Path(__file__).parent
PDF_PATH = FIXTURES_DIR / "exhaustive_test_report.pdf"
OUTPUT_CHECKPOINT = FIXTURES_DIR / "run_output.json"
OUTPUT_APPROVED = FIXTURES_DIR / "run_output_approved.json"


def upload_document() -> dict:
    import mimetypes
    import uuid

    boundary = f"----WebKitFormBoundary{uuid.uuid4().hex}"
    body = bytearray()

    # Form field: doc_mode="exhaustive"
    body.extend(f"--{boundary}\r\n".encode("utf-8"))
    body.extend(b'Content-Disposition: form-data; name="doc_mode"\r\n\r\n')
    body.extend(b"exhaustive\r\n")

    # Form field: llm_provider="gemini"
    body.extend(f"--{boundary}\r\n".encode("utf-8"))
    body.extend(b'Content-Disposition: form-data; name="llm_provider"\r\n\r\n')
    body.extend(b"gemini\r\n")

    # File field
    filename = PDF_PATH.name
    body.extend(f"--{boundary}\r\n".encode("utf-8"))
    body.extend(f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode("utf-8"))
    body.extend(b"Content-Type: application/pdf\r\n\r\n")
    body.extend(PDF_PATH.read_bytes())
    body.extend(b"\r\n")

    body.extend(f"--{boundary}--\r\n".encode("utf-8"))

    req = urllib.request.Request(
        f"{API_BASE}/api/start-document",
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )

    t0 = time.time()
    print(f"Uploading {PDF_PATH.name} ({len(body) / 1024:.1f} KB) to {API_BASE}/api/start-document (doc_mode=exhaustive)...")
    with urllib.request.urlopen(req) as resp:
        res_data = json.loads(resp.read().decode("utf-8"))
    elapsed = time.time() - t0
    print(f"Uploaded successfully in {elapsed:.1f}s. Thread ID: {res_data.get('thread_id')}")
    print(f"Initial Status: {res_data.get('status')}")
    return res_data


def poll_status(thread_id: str, target_statuses=("awaiting_approval", "completed"), max_wait=300) -> dict:
    t0 = time.time()
    url = f"{API_BASE}/api/status/{thread_id}"
    while time.time() - t0 < max_wait:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        status = data.get("status")
        elapsed = time.time() - t0
        print(f"  [{elapsed:.1f}s] status: {status}")
        if status in target_statuses:
            return data
        if status == "failed":
            raise RuntimeError(f"Pipeline failed: {data}")
        time.sleep(4)
    raise TimeoutError(f"Exceeded max wait time of {max_wait}s waiting for {target_statuses}")


def approve_checkpoint(thread_id: str) -> dict:
    url = f"{API_BASE}/api/approve"
    payload = json.dumps({
        "thread_id": thread_id,
        "is_approved": True,
        "reviewer_notes": "",
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    print(f"Approving thread {thread_id}...")
    with urllib.request.urlopen(req) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    elapsed = time.time() - t0
    print(f"Approved in {elapsed:.1f}s. Status: {data.get('status')}")
    return data


def main():
    start_time = time.time()
    res = upload_document()
    thread_id = res["thread_id"]

    # If start_document returns after execution, status might already be awaiting_approval
    if res.get("status") != "awaiting_approval":
        print("Polling until awaiting_approval...")
        res = poll_status(thread_id, target_statuses=("awaiting_approval", "completed"))

    print(f"\n--- Checkpoint Reached in {time.time() - start_time:.1f}s ---")
    coverage = res.get("coverage_report") or {}
    summary = coverage.get("summary") or {}
    print("Coverage Summary:")
    print(f"  Total Pages: {summary.get('total_pages')}")
    print(f"  Scanned Pages: {coverage.get('scanned_pages')}")
    print(f"  Total Sections: {summary.get('total_sections')}")
    print(f"  Extracted Facts: {summary.get('total_facts')}")
    print(f"  Verified Facts: {summary.get('verified_facts')}")
    print(f"  Unverified Facts: {summary.get('unverified_facts')}")

    with open(OUTPUT_CHECKPOINT, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2, ensure_ascii=False)
    print(f"Saved checkpoint output to {OUTPUT_CHECKPOINT}")

    # Approve
    print("\n--- Approving Checkpoint to run Writer Node ---")
    approved_res = approve_checkpoint(thread_id)
    if approved_res.get("status") != "completed":
        print("Polling until completed...")
        approved_res = poll_status(thread_id, target_statuses=("completed",))

    print(f"\n--- Pipeline Completed in {time.time() - start_time:.1f}s ---")
    report_text = approved_res.get("final_report") or ""
    print(f"Final Report Length: {len(report_text)} chars")
    print(f"Preview (first 400 chars):\n{report_text[:400]}...\n")

    with open(OUTPUT_APPROVED, "w", encoding="utf-8") as f:
        json.dump(approved_res, f, indent=2, ensure_ascii=False)
    print(f"Saved approved output to {OUTPUT_APPROVED}")


if __name__ == "__main__":
    main()
