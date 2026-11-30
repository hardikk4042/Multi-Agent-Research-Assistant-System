"""Exhaustive PDF parser.

Provides:
- ``parse_pages``   — extract text page-by-page with PyMuPDF; flag scanned pages.
- ``make_sections`` — group pages into overlapping sections.

Both ``section_size`` and ``overlap`` are configurable via config.py and
must never be hard-coded in callers.

50 MB upload limit is enforced here (raises ``ValueError``).
"""
from __future__ import annotations

import os
import uuid
from typing import Any, Dict, List, Tuple

import fitz  # PyMuPDF

MAX_FILE_BYTES = 50 * 1024 * 1024  # 50 MB


# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------

PageDict = Dict[str, Any]   # {page: int, text: str, is_scanned: bool}
SectionDict = Dict[str, Any]  # {section_id: str, page_range: [int, int], text: str}


# ---------------------------------------------------------------------------
# Page parsing
# ---------------------------------------------------------------------------

def parse_pages(path: str) -> Tuple[List[PageDict], List[int]]:
    """Extract text from every page of a PDF, 1-based.

    Parameters
    ----------
    path:
        Absolute path to the PDF file.

    Returns
    -------
    pages:
        List of ``PageDict`` with keys ``page`` (1-based int), ``text`` (str),
        and ``is_scanned`` (bool — True when the page has no text layer).
    scanned_pages:
        1-based page numbers that have no extractable text.

    Raises
    ------
    ValueError
        If the file exceeds the 50 MB limit or is not a PDF.
    """
    file_size = os.path.getsize(path)
    if file_size > MAX_FILE_BYTES:
        raise ValueError(
            f"File is {file_size / (1024 * 1024):.1f} MB — exceeds the 50 MB limit."
        )

    doc = fitz.open(path)
    pages: List[PageDict] = []
    scanned: List[int] = []

    for idx in range(len(doc)):
        page_obj = doc.load_page(idx)
        text = page_obj.get_text("text").strip()
        page_num = idx + 1  # 1-based
        is_scanned = len(text) == 0
        if is_scanned:
            scanned.append(page_num)
        pages.append({"page": page_num, "text": text, "is_scanned": is_scanned})

    doc.close()
    return pages, scanned


# ---------------------------------------------------------------------------
# Sectioning
# ---------------------------------------------------------------------------

def make_sections(
    pages: List[PageDict],
    section_size: int,
    overlap: int,
) -> List[SectionDict]:
    """Group pages into overlapping sections.

    Rules
    -----
    - Each section spans exactly ``section_size`` pages (or fewer for the last).
    - Consecutive sections overlap by ``overlap`` pages so boundary content
      is covered by both adjacent sections.
    - Every page is guaranteed to belong to at least one section.
    - Scanned (empty) pages are included in sections but contribute empty text.

    Parameters
    ----------
    pages:
        Output of ``parse_pages``.
    section_size:
        Number of pages per section (must be ≥ 1).
    overlap:
        Number of pages shared between adjacent sections (must be < section_size).

    Returns
    -------
    List of ``SectionDict`` with keys:
        ``section_id``  — unique string identifier,
        ``page_range``  — ``[first_page, last_page]`` (inclusive, 1-based),
        ``text``        — concatenated text with ``[Page N]`` markers.
    """
    if section_size < 1:
        raise ValueError("section_size must be at least 1")
    if overlap < 0 or overlap >= section_size:
        raise ValueError("overlap must be 0 ≤ overlap < section_size")
    if not pages:
        return []

    step = section_size - overlap  # advance per window
    sections: List[SectionDict] = []
    n = len(pages)
    start = 0

    while start < n:
        end = min(start + section_size, n)
        window = pages[start:end]

        # Build text with [Page N] markers (skip scanned pages' text)
        parts = []
        for p in window:
            marker = f"[Page {p['page']}]"
            parts.append(f"{marker}\n{p['text']}" if p["text"] else marker)
        text = "\n\n".join(parts)

        sections.append({
            "section_id": str(uuid.uuid4()),
            "page_range": [window[0]["page"], window[-1]["page"]],
            "text": text,
        })

        # If this window already reached the end, stop
        if end == n:
            break
        start += step

    return sections


__all__ = ["parse_pages", "make_sections", "MAX_FILE_BYTES", "PageDict", "SectionDict"]
