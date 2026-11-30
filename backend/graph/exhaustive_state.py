"""State schema for the Exhaustive Document Review pipeline.

Kept entirely separate from ResearchState so the existing research/RAG
pipeline is never affected by exhaustive-mode fields.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from typing_extensions import TypedDict


class ExhaustiveState(TypedDict, total=False):
    """Shared mutable state for the exhaustive review graph.

    Fields
    ------
    thread_id       : Unique run identifier (UUID4 string).
    mode            : Always ``"exhaustive"`` for this graph.
    query_or_filename : Absolute path to the uploaded file.

    pages           : List of ``{page: int, text: str, is_scanned: bool}`` dicts.
    scanned_pages   : 1-based page numbers where no text layer was detected.
    sections        : ``{section_id, page_range, text}`` groups produced by sectioning.

    raw_facts       : Pydantic-validated facts from Gemini per section.
    failed_sections : section_ids where extraction failed after MAX_RETRIES.

    citation_facts  : Facts after citation verification (adds ``status`` / ``corrected_page``).
    coverage_report : ``{sections: [...], scanned_pages: [...], summary: {...}}``.

    human_feedback  : Free-text notes from the reviewer.
    is_approved     : Whether the reviewer has approved.
    final_report    : Final Markdown output from the writer node.
    """

    # Identification
    thread_id: str
    mode: Literal["exhaustive"]
    query_or_filename: str

    # Parsing output
    pages: List[Dict[str, Any]]
    scanned_pages: List[int]
    sections: List[Dict[str, Any]]

    # Fact extraction output
    raw_facts: List[Dict[str, Any]]
    failed_sections: List[str]

    # Verification output
    citation_facts: List[Dict[str, Any]]
    coverage_report: Optional[Dict[str, Any]]

    # HITL (mirrors ResearchState)
    human_feedback: str
    is_approved: bool
    final_report: Optional[str]


__all__ = ["ExhaustiveState"]
