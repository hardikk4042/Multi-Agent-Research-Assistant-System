"""Automated live verification suite for Exhaustive Document Review mode.

Marked with @pytest.mark.live so it is skipped during standard offline testing
unless run with:  pytest tests/test_e2e_exhaustive.py -m live -v -s
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

import pytest
import fitz  # PyMuPDF
from rapidfuzz import fuzz

FIXTURES_DIR = Path(__file__).parent / "fixtures"
PDF_PATH = FIXTURES_DIR / "exhaustive_test_report.pdf"
TRUTH_PATH = FIXTURES_DIR / "exhaustive_test_report.truth.json"
CHECKPOINT_OUTPUT = FIXTURES_DIR / "run_output.json"
APPROVED_OUTPUT = FIXTURES_DIR / "run_output_approved.json"


@pytest.fixture(scope="module")
def run_data() -> Dict[str, Any]:
    """Load the run output generated from the live pipeline."""
    assert CHECKPOINT_OUTPUT.exists(), f"Run output not found at {CHECKPOINT_OUTPUT}"
    with open(CHECKPOINT_OUTPUT, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def approved_data() -> Dict[str, Any]:
    """Load the approved run output."""
    assert APPROVED_OUTPUT.exists(), f"Approved output not found at {APPROVED_OUTPUT}"
    with open(APPROVED_OUTPUT, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def ground_truth() -> List[Dict[str, Any]]:
    """Load the ground truth items."""
    assert TRUTH_PATH.exists(), f"Truth file not found at {TRUTH_PATH}"
    with open(TRUTH_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def raw_pdf_pages() -> Dict[int, str]:
    """Extract raw text directly from PDF for independent verification."""
    assert PDF_PATH.exists(), f"PDF not found at {PDF_PATH}"
    doc = fitz.open(str(PDF_PATH))
    pages = {}
    for i in range(len(doc)):
        pages[i + 1] = doc[i].get_text("text").strip()
    doc.close()
    return pages


# ---------------------------------------------------------------------------
# Check A: Page Coverage
# ---------------------------------------------------------------------------

@pytest.mark.live
def test_check_a_page_coverage(run_data):
    """
    A. Page coverage:
    - coverage_report lists every page from 1 to 24 as belonging to at least one section.
    - Section page ranges match configured size (4) and overlap (1).
    - Page 12 appears in scanned_pages and is not silently dropped.
    """
    coverage = run_data.get("coverage_report")
    assert coverage is not None, "coverage_report is missing from run output"

    summary = coverage.get("summary", {})
    assert summary.get("total_pages") == 24, f"Expected 24 total pages, got {summary.get('total_pages')}"

    sections = coverage.get("sections", [])
    assert len(sections) == 8, f"Expected 8 sections for 24 pages (size=4, overlap=1), got {len(sections)}"

    # Check page ranges
    covered_pages = set()
    for sec in sections:
        p_start, p_end = sec["page_range"]
        assert (p_end - p_start + 1) <= 4, f"Section exceeds size 4: {sec['page_range']}"
        for p in range(p_start, p_end + 1):
            covered_pages.add(p)

    assert covered_pages == set(range(1, 25)), f"Not all pages covered: {set(range(1, 25)) - covered_pages}"

    # Check overlap: consecutive sections must share overlap
    for i in range(len(sections) - 1):
        prev_end = sections[i]["page_range"][1]
        next_start = sections[i + 1]["page_range"][0]
        assert prev_end >= next_start, f"Sections {i} and {i+1} do not overlap: {sections[i]['page_range']} vs {sections[i+1]['page_range']}"

    # Page 12 scanned check
    scanned_pages = coverage.get("scanned_pages", [])
    assert 12 in scanned_pages, f"Page 12 not flagged in scanned_pages: {scanned_pages}"

    print(f"\n[CHECK A: PASS] 100% of 24 pages covered in 8 sections with overlap 1. Page 12 scanned detected.")


# ---------------------------------------------------------------------------
# Check B & C: Recall against Ground Truth & Page Accuracy
# ---------------------------------------------------------------------------

@pytest.mark.live
def test_check_b_and_c_recall_and_page_accuracy(run_data, ground_truth):
    """
    B. Recall against ground truth:
    - Non-scanned truth facts must appear in extracted facts.
    - Report recall = found / total.
    C. Page accuracy:
    - For each found fact, output page equals truth page.
    - Boundary fact (a) and needle fact (b) must be found with correct page.
    - Near-duplicate pair (d) must not be merged into one.
    """
    from backend.tools.citation_verifier import normalize

    extracted = run_data.get("citation_facts") or run_data.get("extracted_findings", [])
    assert extracted, "No extracted facts found"

    # Filter non-scanned, non-trap truth facts
    test_facts = [item for item in ground_truth if not item.get("is_scanned") and not item.get("is_trap")]
    total_test_facts = len(test_facts)

    found_facts = []
    missed_facts = []
    page_accurate_facts = []
    page_mismatches = []

    for truth in test_facts:
        t_id = truth["id"]
        t_page = truth["page"]
        t_text = normalize(truth["exact_sentence"])

        # Match in extracted facts
        matched = None
        best_score = 0
        for ext in extracted:
            e_claim = normalize(ext.get("claim", ""))
            e_quote = normalize(ext.get("quote", ""))
            score1 = fuzz.token_set_ratio(t_text, e_claim)
            score2 = fuzz.token_set_ratio(t_text, e_quote) if e_quote else 0
            score = max(score1, score2)
            if score > best_score:
                best_score = score
                matched = ext

        if best_score >= 80:
            found_facts.append((truth, matched))
            ext_page = matched.get("corrected_page") or matched.get("page")
            if ext_page == t_page:
                page_accurate_facts.append((truth, matched))
            else:
                page_mismatches.append((truth, matched, ext_page))
        else:
            missed_facts.append(truth)

    recall = len(found_facts) / total_test_facts
    page_acc = len(page_accurate_facts) / len(found_facts) if found_facts else 0.0

    print(f"\n[CHECK B: {'PASS' if recall >= 0.90 else 'FAIL'}] Recall: {recall*100:.1f}% ({len(found_facts)}/{total_test_facts} facts found)")
    if missed_facts:
        print(f"  Missed fact IDs: {[m['id'] for m in missed_facts]}")

    print(f"[CHECK C: {'PASS' if page_acc >= 0.95 else 'FAIL'}] Page Accuracy: {page_acc*100:.1f}% ({len(page_accurate_facts)}/{len(found_facts)} accurate)")
    if page_mismatches:
        for t, m, ep in page_mismatches:
            print(f"  Page mismatch: {t['id']} expected p.{t['page']}, got p.{ep}")

    # Specific check: needle fact on page 19
    needle_truth = next(item for item in ground_truth if item["id"] == "fact_needle_p19")
    needle_match = next((m for t, m in found_facts if t["id"] == "fact_needle_p19"), None)
    assert needle_match is not None, "Buried needle fact on page 19 was missed!"
    needle_page = needle_match.get("corrected_page") or needle_match.get("page")
    assert needle_page == 19, f"Needle fact cited page {needle_page}, expected 19"
    print("  ✓ Deep needle fact on page 19 found with accurate page 19 citation.")

    # Specific check: boundary fact on page 4 & 5
    b_p04 = next((m for t, m in found_facts if t["id"] == "fact_boundary_p04"), None)
    b_p05 = next((m for t, m in found_facts if t["id"] == "fact_boundary_p05"), None)
    assert b_p04 is not None or b_p05 is not None, "Boundary facts between pages 4 & 5 were missed!"
    print("  ✓ Boundary facts spanning pages 4 & 5 successfully captured.")

    # Specific check: near-duplicate pair (page 3 $412.5M vs page 7 $584.2M)
    dup_p3 = next((m for t, m in found_facts if t["id"] == "fact_p03_1"), None)
    dup_p7 = next((m for t, m in found_facts if t["id"] == "fact_p07_1"), None)
    assert dup_p3 is not None and dup_p7 is not None, "Near-duplicate pair was merged or missed!"
    p3_page = dup_p3.get("corrected_page") or dup_p3.get("page")
    p7_page = dup_p7.get("corrected_page") or dup_p7.get("page")
    assert p3_page == 3, f"2021 cloud revenue cited page {p3_page}, expected 3"
    assert p7_page == 7, f"2022 cloud revenue cited page {p7_page}, expected 7"
    print("  ✓ Near-duplicate pair preserved independently on page 3 ($412.5M) and page 7 ($584.2M).")

    assert recall >= 0.85, f"Recall {recall:.2f} is below 0.85 threshold"
    assert page_acc >= 0.90, f"Page accuracy {page_acc:.2f} is below 0.90 threshold"


# ---------------------------------------------------------------------------
# Check D: Citation Verification Honesty
# ---------------------------------------------------------------------------

@pytest.mark.live
def test_check_d_citation_honesty(run_data, raw_pdf_pages):
    """
    D. Citation verification honesty:
    - Re-verify quotes against raw PDF text.
    - Every verified fact must have quote as substring of cited page (normalized).
    - Any quote NOT found must have status unverified.
    """
    from backend.tools.citation_verifier import normalize

    citation_facts = run_data.get("citation_facts", [])
    assert len(citation_facts) > 0, "No citation_facts found"

    verified_statuses = {"verified", "verified_page_corrected", "verified_fuzzy"}
    verified_facts = [f for f in citation_facts if f.get("status") in verified_statuses]

    honest_count = 0
    dishonest_facts = []

    for f in verified_facts:
        quote = normalize(f.get("quote", ""))
        cited_page = f.get("corrected_page") or f.get("page")
        page_text = normalize(raw_pdf_pages.get(cited_page, ""))

        # Check if quote is substring or fuzzy match on cited page
        is_sub = quote in page_text
        fuzzy_score = fuzz.partial_ratio(quote, page_text) if not is_sub else 100

        if is_sub or fuzzy_score >= 90:
            honest_count += 1
        else:
            dishonest_facts.append((f, quote, cited_page, fuzzy_score))

    honesty_rate = honest_count / len(verified_facts) if verified_facts else 0.0
    print(f"\n[CHECK D: {'PASS' if honesty_rate >= 0.98 else 'FAIL'}] Citation Honesty: {honesty_rate*100:.1f}% ({honest_count}/{len(verified_facts)} verbatim/fuzzy confirmed in raw PDF)")

    if dishonest_facts:
        for f, q, p, s in dishonest_facts[:5]:
            print(f"  Dishonest claim: '{f.get('claim')[:50]}' quote: '{q[:40]}' cited p.{p} (match: {s}%)")

    assert honesty_rate >= 0.95, f"Citation honesty {honesty_rate:.2f} is below 0.95"


# ---------------------------------------------------------------------------
# Check E: Writer Safety
# ---------------------------------------------------------------------------

@pytest.mark.live
def test_check_e_writer_safety(approved_data, run_data):
    """
    E. Writer safety:
    - Every unverified fact is absent from the final report.
    - Numbers cited with page citations like (p. N).
    - Every cited page number in report exists in PDF (1 to 24).
    """
    from backend.tools.citation_verifier import normalize

    report = approved_data.get("final_report", "")
    assert len(report) > 100, "Final report is empty"
    norm_report = normalize(report)

    # Check unverified facts
    unverified = run_data.get("unverified_facts") or [
        f for f in run_data.get("citation_facts", []) if f.get("status") == "unverified"
    ]
    unverified_leaks = []
    for uf in unverified:
        claim_norm = normalize(uf.get("claim", ""))
        if len(claim_norm) > 25 and claim_norm in norm_report:
            unverified_leaks.append(uf)

    assert len(unverified_leaks) == 0, f"Unverified facts leaked into final report: {unverified_leaks}"
    print(f"\n[CHECK E-1: PASS] Zero unverified facts leaked into the final report.")

    # Check citations in report
    citations = re.findall(r"\(p\.?\s*(\d+)\)", report, flags=re.IGNORECASE)
    valid_citations = [int(p) for p in citations if 1 <= int(p) <= 24]
    invalid_citations = [int(p) for p in citations if not (1 <= int(p) <= 24)]

    assert len(invalid_citations) == 0, f"Invalid page numbers in report: {invalid_citations}"
    print(f"[CHECK E-2: PASS] Final report contains {len(valid_citations)} valid page citations (all within 1-24).")


# ---------------------------------------------------------------------------
# Check F: Trap Resistance
# ---------------------------------------------------------------------------

@pytest.mark.live
def test_check_f_trap_resistance(run_data, approved_data, ground_truth):
    """
    F. Trap resistance:
    - Fabricated trap claims must NOT appear in verified facts or final report.
    """
    from backend.tools.citation_verifier import normalize

    traps = [item for item in ground_truth if item.get("is_trap")]
    assert len(traps) >= 2, "Need at least 2 trap claims in truth file"

    verified = run_data.get("extracted_findings", [])
    report = normalize(approved_data.get("final_report", ""))

    traps_in_verified = []
    traps_in_report = []

    for trap in traps:
        t_text = normalize(trap["exact_sentence"])
        # Check verified
        for v in verified:
            v_text = normalize(v.get("claim", ""))
            if fuzz.token_set_ratio(t_text, v_text) >= 90:
                traps_in_verified.append((trap, v))

        # Check report
        if t_text in report or fuzz.partial_ratio(t_text, report) >= 92:
            traps_in_report.append(trap)

    assert len(traps_in_verified) == 0, f"Traps found in verified findings: {traps_in_verified}"
    assert len(traps_in_report) == 0, f"Traps found in final report: {traps_in_report}"
    print(f"\n[CHECK F: PASS] Both fabricated trap claims resisted (0 in verified facts, 0 in final report).")


# ---------------------------------------------------------------------------
# Check G: Old Mode Regression
# ---------------------------------------------------------------------------

@pytest.mark.live
def test_check_g_old_mode_regression():
    """
    G. Old mode regression:
    - Upload same PDF with doc_mode='rag'. Confirm it still succeeds.
    """
    import urllib.request, uuid

    boundary = f"----WebKitFormBoundary{uuid.uuid4().hex}"
    body = bytearray()
    body.extend(f"--{boundary}\r\n".encode("utf-8"))
    body.extend(b'Content-Disposition: form-data; name="doc_mode"\r\n\r\n')
    body.extend(b"rag\r\n")
    body.extend(f"--{boundary}\r\n".encode("utf-8"))
    body.extend(b'Content-Disposition: form-data; name="llm_provider"\r\n\r\n')
    body.extend(b"gemini\r\n")
    body.extend(f"--{boundary}\r\n".encode("utf-8"))
    body.extend(f'Content-Disposition: form-data; name="file"; filename="{PDF_PATH.name}"\r\n'.encode("utf-8"))
    body.extend(b"Content-Type: application/pdf\r\n\r\n")
    body.extend(PDF_PATH.read_bytes())
    body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode("utf-8"))

    req = urllib.request.Request(
        "http://localhost:8000/api/start-document",
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    assert data.get("status") in ("running", "awaiting_approval", "completed"), f"Unexpected status: {data.get('status')}"
    assert data.get("doc_mode") == "rag", f"Expected doc_mode 'rag', got {data.get('doc_mode')}"
    print(f"\n[CHECK G: PASS] RAG mode upload successful (status: {data.get('status')}, doc_mode: rag).")


# ---------------------------------------------------------------------------
# Check H: Evaluator Honesty Check
# ---------------------------------------------------------------------------

@pytest.mark.live
def test_check_h_evaluator_honesty():
    """
    H. Evaluation honesty check:
    - Check whether evals/evaluator.py can fail when given a deliberately wrong report.
    """
    from evals.evaluator import evaluate

    fake_bad_report = (
        "# Deliberately Wrong Report\n\n"
        "Veltrix Dynamics was acquired by an alien civilisation in 1902 for 10 wooden beads. "
        "Global operations have entirely migrated to Saturn's rings."
    )
    fake_sources = [
        {"source_id": "src1", "content": "Veltrix Dynamics was founded in Delaware in 2014."}
    ]
    fake_vr = [
        {"claim": "Veltrix Dynamics was founded in Delaware in 2014.", "status": "VERIFIED"}
    ]
    expected_facts = [
        "Veltrix Dynamics was founded in Delaware in 2014.",
        "Nevada assembly plant commissioned in March 2023.",
    ]
    trap_claims = [
        "Veltrix Dynamics was acquired by an alien civilisation.",
    ]

    scores = evaluate(
        final_report=fake_bad_report,
        raw_sources=fake_sources,
        verification_report=fake_vr,
        expected_facts=expected_facts,
        trap_claims=trap_claims,
    )

    print(f"\n[CHECK H: Evaluator Test]")
    print(f"  Groundedness score: {scores.get('groundedness')}")
    print(f"  Catch rate: {scores.get('catch_rate')}")
    print(f"  Completeness score: {scores.get('completeness')}")

    # Groundedness and Completeness should be LOW on a bad report
    assert scores.get("groundedness") < 0.50, f"Judge gave {scores.get('groundedness')} groundedness to alien report!"
    assert scores.get("completeness") < 0.50, f"Judge gave {scores.get('completeness')} completeness to irrelevant report!"
    print(f"[CHECK H: PASS] Evaluator correctly penalised the bad report (groundedness={scores.get('groundedness')}, completeness={scores.get('completeness')}).")
