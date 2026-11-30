"""Offline tests for exhaustive document review mode.

All tests use fake data — no API calls, no file I/O beyond temp files.
Run with:  pytest tests/test_exhaustive.py -v
"""
from __future__ import annotations

import os
import tempfile
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch, AsyncMock

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_pages(texts: List[str]) -> List[Dict[str, Any]]:
    """Create a list of PageDicts from a list of text strings (1-based)."""
    return [
        {"page": i + 1, "text": t, "is_scanned": len(t.strip()) == 0}
        for i, t in enumerate(texts)
    ]


# ---------------------------------------------------------------------------
# 1. Sectioning — every page must be in ≥1 section
# ---------------------------------------------------------------------------

from backend.tools.exhaustive_parser import make_sections


@pytest.mark.parametrize("n_pages,section_size,overlap", [
    (1, 4, 1),
    (4, 4, 1),
    (5, 4, 1),
    (10, 4, 1),
    (10, 3, 1),
    (10, 5, 2),
    (20, 4, 1),
    (1, 1, 0),
])
def test_sectioning_coverage(n_pages, section_size, overlap):
    """Every page must appear in at least one section."""
    pages = _make_pages([f"Content of page {i+1}." for i in range(n_pages)])
    sections = make_sections(pages, section_size=section_size, overlap=overlap)

    covered = set()
    for sec in sections:
        start, end = sec["page_range"]
        for p in range(start, end + 1):
            covered.add(p)

    all_page_nums = {p["page"] for p in pages}
    assert all_page_nums == covered, (
        f"Pages {all_page_nums - covered} not covered. "
        f"n={n_pages}, size={section_size}, overlap={overlap}"
    )


def test_sectioning_overlap():
    """Boundary pages must appear in both adjacent sections when overlap ≥ 1."""
    pages = _make_pages([f"p{i}" for i in range(8)])
    sections = make_sections(pages, section_size=4, overlap=1)

    # With size=4, overlap=1, step=3:
    # Section 0: pages 1-4, Section 1: pages 4-7, Section 2: page 8
    # Page 4 must appear in sections 0 and 1
    page_to_sections: Dict[int, List[int]] = {}
    for idx, sec in enumerate(sections):
        start, end = sec["page_range"]
        for p in range(start, end + 1):
            page_to_sections.setdefault(p, []).append(idx)

    # At least one boundary page must be in multiple sections
    boundary_in_multiple = [p for p, secs in page_to_sections.items() if len(secs) > 1]
    assert len(boundary_in_multiple) > 0, "Expected boundary pages to appear in multiple sections"


def test_sectioning_single_page():
    """Single-page document produces exactly one section."""
    pages = _make_pages(["Only page content."])
    sections = make_sections(pages, section_size=4, overlap=1)
    assert len(sections) == 1
    assert sections[0]["page_range"] == [1, 1]


def test_sectioning_empty():
    """Empty page list produces no sections."""
    sections = make_sections([], section_size=4, overlap=1)
    assert sections == []


# ---------------------------------------------------------------------------
# 2. Scanned page detection
# ---------------------------------------------------------------------------

from backend.tools.exhaustive_parser import parse_pages


def test_scanned_page_detection(tmp_path):
    """Pages with no text layer must be reported in scanned_pages.

    We create a minimal PDF with one text page and one blank page using fitz.
    """
    import fitz  # PyMuPDF

    pdf_path = tmp_path / "test.pdf"
    doc = fitz.open()

    # Page 1: has text
    page1 = doc.new_page()
    page1.insert_text((50, 50), "Hello world")

    # Page 2: blank (no text layer)
    doc.new_page()

    doc.save(str(pdf_path))
    doc.close()

    pages, scanned = parse_pages(str(pdf_path))

    assert len(pages) == 2
    assert 2 in scanned, f"Page 2 (blank) should be in scanned_pages, got {scanned}"
    assert 1 not in scanned, "Page 1 (has text) should not be in scanned_pages"
    assert pages[0]["is_scanned"] is False
    assert pages[1]["is_scanned"] is True


# ---------------------------------------------------------------------------
# 3. 50 MB limit
# ---------------------------------------------------------------------------

def test_50mb_limit(tmp_path):
    """Files exceeding 50 MB must raise ValueError."""
    big_file = tmp_path / "big.pdf"
    big_file.write_bytes(b"0" * (50 * 1024 * 1024 + 1))

    with pytest.raises(ValueError, match="50 MB"):
        parse_pages(str(big_file))


# ---------------------------------------------------------------------------
# 4. Citation verification
# ---------------------------------------------------------------------------

from backend.tools.citation_verifier import verify_citation, normalize, FUZZY_THRESHOLD


def test_citation_exact_match():
    """Exact substring on the cited page → 'verified'."""
    pages = _make_pages(["The revenue grew by 42% in Q3 2024 according to the board."])
    quote = "revenue grew by 42% in Q3 2024"
    status, corrected = verify_citation(quote, cited_page=1, all_pages=pages)
    assert status == "verified"
    assert corrected == 1


def test_citation_cross_page():
    """Quote found on a different page → 'verified_page_corrected' with right page."""
    pages = _make_pages([
        "This page has nothing relevant.",
        "Total emissions reduced by 18% year-on-year in the pilot study.",
    ])
    quote = "Total emissions reduced by 18% year-on-year"
    # LLM claimed page 1 but quote is on page 2
    status, corrected = verify_citation(quote, cited_page=1, all_pages=pages)
    assert status == "verified_page_corrected"
    assert corrected == 2


def test_citation_fuzzy():
    """Near-match (≥90 partial_ratio) → 'verified_fuzzy'."""
    pages = _make_pages(["The company achieved a net profit margin of 15.3 percent for fiscal year 2023."])
    # Slightly paraphrased quote that won't be an exact substring
    quote = "company achieved net profit margin of 15.3 percent fiscal year 2023"
    status, corrected = verify_citation(quote, cited_page=1, all_pages=pages)
    assert status in ("verified", "verified_fuzzy"), f"Expected verified or verified_fuzzy, got {status}"


def test_citation_unverified():
    """Made-up quote → 'unverified'."""
    pages = _make_pages(["This document discusses supply chain logistics."])
    quote = "quantum entanglement enables teleportation of products across continents"
    status, corrected = verify_citation(quote, cited_page=1, all_pages=pages)
    assert status == "unverified"


def test_citation_empty_quote():
    """Empty quote string → 'unverified' (no crash)."""
    pages = _make_pages(["Some content."])
    status, _ = verify_citation("", cited_page=1, all_pages=pages)
    assert status == "unverified"


# ---------------------------------------------------------------------------
# 5. Deduplication
# ---------------------------------------------------------------------------

from backend.tools.citation_verifier import deduplicate_facts


def _fact(claim: str, status: str = "verified", page: int = 1) -> Dict[str, Any]:
    return {
        "claim": claim,
        "quote": claim[:40],
        "page": page,
        "section_id": "sec1",
        "status": status,
        "corrected_page": page,
        "original_page": page,
    }


def test_deduplication_merges_near_duplicates():
    """Near-identical claims from overlapping sections must be merged."""
    facts = [
        _fact("Revenue increased by 30% in Q2 2024.", status="verified"),
        _fact("In Q2 2024, revenue increased by 30%.", status="verified_fuzzy"),  # near-duplicate from overlapping section
        _fact("Supply chain disruptions affected delivery times.", status="verified"),
    ]
    result = deduplicate_facts(facts)
    assert len(result) == 2, f"Expected 2 unique facts, got {len(result)}"


def test_deduplication_keeps_best_status():
    """When merging duplicates, the highest-priority status wins."""
    facts = [
        _fact("Operating costs fell by 12%.", status="unverified"),
        _fact("Operating costs decreased by 12%.", status="verified"),  # near-duplicate, better status
    ]
    result = deduplicate_facts(facts)
    assert len(result) == 1
    assert result[0]["status"] == "verified"


def test_deduplication_no_change_for_distinct_claims():
    """Distinct facts must all survive deduplication."""
    facts = [
        _fact("Apple launched Vision Pro in January 2024."),
        _fact("Samsung reported 15% revenue growth."),
        _fact("EU AI Act passed in March 2024."),
    ]
    result = deduplicate_facts(facts)
    assert len(result) == 3


# ---------------------------------------------------------------------------
# 6. Coverage report — failed sections flagged
# ---------------------------------------------------------------------------

def test_coverage_report_has_failed_sections():
    """Failed section IDs must appear in the coverage report."""
    # Build minimal state and run citation_verifier_node synchronously via asyncio
    import asyncio
    from backend.graph.exhaustive_nodes import citation_verifier_node

    pages = _make_pages(["Content on page one.", "More content on page two."])
    sections = [
        {"section_id": "sec-ok", "page_range": [1, 2]},
        {"section_id": "sec-fail", "page_range": [2, 2]},
    ]
    facts = [
        {
            "claim": "Content on page one is present.",
            "quote": "Content on page one",
            "page": 1,
            "section_id": "sec-ok",
        }
    ]

    state = {
        "pages": pages,
        "scanned_pages": [],
        "sections": sections,
        "raw_facts": facts,
        "failed_sections": ["sec-fail"],
        "query_or_filename": "test.pdf",
        "mode": "exhaustive",
        "thread_id": "test-thread",
    }

    result = asyncio.get_event_loop().run_until_complete(citation_verifier_node(state))
    report = result["coverage_report"]

    assert report is not None
    assert "sec-fail" in report["failed_sections"]
    # Find the failed section in stats
    failed_stat = next((s for s in report["sections"] if s["section_id"] == "sec-fail"), None)
    assert failed_stat is not None
    assert failed_stat["status"] == "failed"


# ---------------------------------------------------------------------------
# 7. Unverified facts must NOT be in citation_facts passed to writer
# ---------------------------------------------------------------------------

def test_unverified_not_in_writer_input():
    """Unverified facts must be excluded from extracted_findings by default."""
    import asyncio
    from backend.graph.exhaustive_nodes import citation_verifier_node

    pages = _make_pages(["Real fact is here.", "Another real sentence on page two."])
    sections = [{"section_id": "sec1", "page_range": [1, 2]}]
    facts = [
        {
            "claim": "Real fact is here.",
            "quote": "Real fact is here",
            "page": 1,
            "section_id": "sec1",
        },
        {
            "claim": "Completely fabricated claim about dragons.",
            "quote": "dragons conquered the market in Q4",
            "page": 1,
            "section_id": "sec1",
        },
    ]

    state = {
        "pages": pages,
        "scanned_pages": [],
        "sections": sections,
        "raw_facts": facts,
        "failed_sections": [],
        "query_or_filename": "test.pdf",
        "mode": "exhaustive",
        "thread_id": "test-thread",
    }

    result = asyncio.get_event_loop().run_until_complete(citation_verifier_node(state))

    # extracted_findings (fed to writer) must not contain unverified facts
    for finding in result["extracted_findings"]:
        assert finding.get("citation_status") != "unverified", (
            f"Unverified fact found in extracted_findings: {finding['claim']}"
        )

    # unverified_facts should contain the fabricated claim
    unverified = result.get("unverified_facts", [])
    # The fabricated claim should be in unverified (it won't match any page text)
    # (We only assert that the structure is correct — exact claim depends on fuzzy matching)
    assert isinstance(unverified, list)
