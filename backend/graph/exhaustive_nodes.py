"""LangGraph nodes for the Exhaustive Document Review pipeline.

Nodes
-----
exhaustive_extractor_node
    Concurrently calls Gemini for each section to extract structured facts.
    Retries on JSON parse failure up to MAX_RETRIES times.
    Marks sections that keep failing as ``failed_sections`` without crashing.

citation_verifier_node
    Runs 3-pass citation verification on every raw fact, deduplicates,
    builds a coverage report, and splits facts into verified / unverified.

writer_node is reused from backend.graph.nodes (imported in exhaustive_workflow).
"""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

from ..config import get_llm, settings
from ..tools.exhaustive_parser import parse_pages, make_sections
from ..tools.citation_verifier import verify_citation, deduplicate_facts


# ---------------------------------------------------------------------------
# Pydantic model for structured LLM output
# ---------------------------------------------------------------------------

class ExtractedFact(BaseModel):
    """A single fact extracted from a document section."""

    claim: str = Field(..., description="Paraphrased finding (1–2 sentences)")
    quote: str = Field(..., description="Verbatim quote copied from the source, ≤40 words")
    page: int = Field(..., description="1-based page number where the quote appears")
    section_id: str = Field(..., description="ID of the section this fact came from")

    @field_validator("quote")
    @classmethod
    def quote_max_40_words(cls, v: str) -> str:
        words = v.split()
        if len(words) > 40:
            return " ".join(words[:40])
        return v


class SectionFacts(BaseModel):
    """Container returned by Gemini for one section."""
    facts: List[ExtractedFact] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_EXTRACT_PROMPT_TEMPLATE = """\
You are a precise document analyst. Read the following section of a document and \
extract every distinct factual claim it contains.

RULES:
1. For each claim, provide:
   - "claim": a one-sentence paraphrase (your own words)
   - "quote": the exact verbatim text from the source (copy-paste, ≤40 words)
   - "page": the 1-based page number where the quote appears (use the [Page N] markers)
   - "section_id": "{section_id}"
2. Only include facts grounded in the text below. Do NOT invent anything.
3. Return ONLY valid JSON in this exact format:
   {{"facts": [{{"claim": "...", "quote": "...", "page": N, "section_id": "{section_id}"}}]}}

DOCUMENT SECTION (pages {page_start}–{page_end}):
{text}
"""


async def _extract_section(
    section: Dict[str, Any],
    llm: Any,
    semaphore: asyncio.Semaphore,
    max_retries: int,
) -> tuple[List[Dict[str, Any]], Optional[str]]:
    """Extract facts from one section. Returns (facts, failed_section_id|None)."""
    section_id = section["section_id"]
    page_start, page_end = section["page_range"]
    prompt = _EXTRACT_PROMPT_TEMPLATE.format(
        section_id=section_id,
        page_start=page_start,
        page_end=page_end,
        text=section["text"],
    )

    t0 = time.perf_counter()
    async with semaphore:
        for attempt in range(1, max_retries + 1):
            try:
                response = await llm.ainvoke([{"role": "user", "content": prompt}])
                raw = response.content.strip()
                # Strip markdown code fences if present
                raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.MULTILINE)
                raw = re.sub(r"\s*```$", "", raw, flags=re.MULTILINE)

                data = json.loads(raw)
                section_facts = SectionFacts.model_validate(data)
                facts = [f.model_dump() for f in section_facts.facts]
                elapsed = time.perf_counter() - t0
                tokens = getattr(response, "usage_metadata", None)
                token_info = ""
                if tokens:
                    token_info = f", tokens={getattr(tokens, 'total_token_count', '?')}"
                print(
                    f"[extractor] section {section_id[:8]} pages {page_start}-{page_end}: "
                    f"{len(facts)} facts, {elapsed:.1f}s{token_info}"
                )
                return facts, None

            except (json.JSONDecodeError, ValidationError, Exception) as exc:
                print(
                    f"[extractor] section {section_id[:8]} attempt {attempt}/{max_retries} "
                    f"failed: {type(exc).__name__}: {exc}"
                )
                if attempt == max_retries:
                    elapsed = time.perf_counter() - t0
                    print(
                        f"[extractor] section {section_id[:8]} FAILED after {max_retries} "
                        f"retries ({elapsed:.1f}s) — marking as failed"
                    )
                    return [], section_id
                await asyncio.sleep(0.5 * attempt)

    return [], section_id  # unreachable but satisfies type checker


# ---------------------------------------------------------------------------
# exhaustive_extractor_node
# ---------------------------------------------------------------------------

async def exhaustive_extractor_node(state: Dict, config: Dict | None = None) -> Dict:
    """Parse the PDF, build sections, and extract structured facts from each.

    Uses ``asyncio.Semaphore`` to limit concurrent LLM calls to
    ``settings.EXHAUSTIVE_CONCURRENCY``.

    Writes to state
    ---------------
    ``pages``, ``scanned_pages``, ``sections``, ``raw_facts``, ``failed_sections``
    """
    config = config or {}
    cfgurable = config.get("configurable", {})
    llm = get_llm(
        api_key_override=cfgurable.get("api_key"),
        provider_override=cfgurable.get("llm_provider"),
    )
    # Temperature 0 for deterministic structured output
    llm = llm.bind(temperature=0)

    file_path: str = state.get("query_or_filename", "")
    section_size: int = settings.EXHAUSTIVE_SECTION_SIZE
    overlap: int = settings.EXHAUSTIVE_OVERLAP
    concurrency: int = settings.EXHAUSTIVE_CONCURRENCY
    max_retries: int = settings.EXHAUSTIVE_MAX_RETRIES

    # ── Parse ────────────────────────────────────────────────────────────────
    print(f"[extractor] parsing file: {file_path}")
    pages, scanned_pages = parse_pages(file_path)
    print(f"[extractor] {len(pages)} pages, {len(scanned_pages)} scanned")

    # ── Section ──────────────────────────────────────────────────────────────
    sections = make_sections(pages, section_size=section_size, overlap=overlap)
    print(f"[extractor] {len(sections)} sections (size={section_size}, overlap={overlap})")

    # ── Extract facts concurrently ───────────────────────────────────────────
    semaphore = asyncio.Semaphore(concurrency)
    tasks = [_extract_section(sec, llm, semaphore, max_retries) for sec in sections]
    results = await asyncio.gather(*tasks)

    all_facts: List[Dict[str, Any]] = []
    failed_sections: List[str] = []
    for facts, failed_id in results:
        all_facts.extend(facts)
        if failed_id:
            failed_sections.append(failed_id)

    print(f"[extractor] total raw facts: {len(all_facts)}, failed sections: {len(failed_sections)}")

    return {
        **state,
        "pages": pages,
        "scanned_pages": scanned_pages,
        "sections": sections,
        "raw_facts": all_facts,
        "failed_sections": failed_sections,
    }


# ---------------------------------------------------------------------------
# citation_verifier_node
# ---------------------------------------------------------------------------

async def citation_verifier_node(state: Dict, config: Dict | None = None) -> Dict:
    """Verify every raw fact against the PDF pages, deduplicate, and build coverage.

    Verification pipeline per fact
    --------------------------------
    Pass 1 → exact substring on cited page                  → ``"verified"``
    Pass 2 → exact substring on another page (auto-correct) → ``"verified_page_corrected"``
    Pass 3 → rapidfuzz partial_ratio ≥ 90                   → ``"verified_fuzzy"``
    Default → ``"unverified"``

    Writes to state
    ---------------
    ``citation_facts``  — verified + fuzzy + page-corrected facts (unverified separate).
    ``coverage_report`` — per-section and overall stats.
    Also replaces ``extracted_findings`` and ``verification_report`` so the
    existing ``writer_node`` and checkpoint flow work without changes.
    """
    pages: List[Dict[str, Any]] = state.get("pages", [])
    sections: List[Dict[str, Any]] = state.get("sections", [])
    raw_facts: List[Dict[str, Any]] = state.get("raw_facts", [])
    failed_sections: List[str] = state.get("failed_sections", [])
    scanned_pages: List[int] = state.get("scanned_pages", [])

    # ── Verify every fact ────────────────────────────────────────────────────
    verified_facts: List[Dict[str, Any]] = []
    for fact in raw_facts:
        quote = fact.get("quote", "")
        cited_page = fact.get("page", 1)
        status, corrected_page = verify_citation(quote, cited_page, pages)
        verified_facts.append({
            **fact,
            "status": status,
            "corrected_page": corrected_page,
            # Keep original page for display (corrected_page is what we trust)
            "original_page": cited_page,
        })

    # ── Deduplicate ───────────────────────────────────────────────────────────
    deduped = deduplicate_facts(verified_facts)
    print(f"[verifier] {len(verified_facts)} facts → {len(deduped)} after dedup")

    # ── Build coverage report ─────────────────────────────────────────────────
    # Map section_id → facts that belong to it
    section_facts_map: Dict[str, List[Dict]] = {s["section_id"]: [] for s in sections}
    for f in deduped:
        sid = f.get("section_id", "")
        if sid in section_facts_map:
            section_facts_map[sid].append(f)

    section_stats = []
    for sec in sections:
        sid = sec["section_id"]
        sec_facts = section_facts_map.get(sid, [])
        is_failed = sid in failed_sections
        counts = {
            "verified": sum(1 for f in sec_facts if f["status"] == "verified"),
            "page_corrected": sum(1 for f in sec_facts if f["status"] == "verified_page_corrected"),
            "fuzzy": sum(1 for f in sec_facts if f["status"] == "verified_fuzzy"),
            "unverified": sum(1 for f in sec_facts if f["status"] == "unverified"),
        }
        total = len(sec_facts)
        if is_failed:
            sec_status = "failed"
        elif total == 0:
            sec_status = "no_facts"
        else:
            sec_status = "ok"

        section_stats.append({
            "section_id": sid,
            "page_range": sec["page_range"],
            "facts_extracted": total,
            "facts_verified": counts["verified"] + counts["page_corrected"] + counts["fuzzy"],
            "facts_unverified": counts["unverified"],
            "status": sec_status,
            "counts": counts,
        })

    total_facts = len(deduped)
    unverified_count = sum(1 for f in deduped if f["status"] == "unverified")
    coverage_report = {
        "sections": section_stats,
        "scanned_pages": scanned_pages,
        "failed_sections": failed_sections,
        "summary": {
            "total_pages": len(pages),
            "scanned_pages": len(scanned_pages),
            "total_sections": len(sections),
            "failed_sections": len(failed_sections),
            "total_facts": total_facts,
            "verified_facts": total_facts - unverified_count,
            "unverified_facts": unverified_count,
        },
    }

    # ── Split facts for checkpoint ────────────────────────────────────────────
    # Only non-unverified facts are shown in the main list (passed to writer).
    # Unverified facts are shown separately for manual review.
    trusted_facts = [f for f in deduped if f["status"] != "unverified"]
    untrusted_facts = [f for f in deduped if f["status"] == "unverified"]

    # Map to the format expected by the existing writer_node and CheckpointPanel:
    # extracted_findings + verification_report
    def _to_finding(f: Dict) -> Dict:
        page = f.get("corrected_page") or f.get("page") or f.get("original_page")
        return {
            "id": f.get("section_id", str(uuid.uuid4())) + "_" + str(page),
            "claim": f["claim"],
            "source_id": "exhaustive",
            "source_title": "Document (exhaustive review)",
            "page": page,
            "quote": f.get("quote", ""),
            "citation_status": f["status"],
            "original_page": f.get("original_page"),
        }

    def _to_verification(f: Dict) -> Dict:
        status_map = {
            "verified": "VERIFIED",
            "verified_page_corrected": "VERIFIED",
            "verified_fuzzy": "VERIFIED",
            "unverified": "UNSUPPORTED",
        }
        reason_map = {
            "verified": "Exact verbatim quote found on the cited page.",
            "verified_page_corrected": f"Quote found on page {f.get('corrected_page')} (LLM cited page {f.get('original_page')}).",
            "verified_fuzzy": "Quote matched with ≥90% fuzzy similarity.",
            "unverified": "Quote could not be found on any page — excluded from report by default.",
        }
        s = f["status"]
        return {
            "id": f.get("section_id", "") + "_" + str(f.get("page", "")),
            "claim": f["claim"],
            "source_id": "exhaustive",
            "source_title": "Document (exhaustive review)",
            "page": f.get("corrected_page") or f.get("page"),
            "quote": f.get("quote", ""),
            "citation_status": s,
            "original_page": f.get("original_page"),
            "status": status_map.get(s, "WEAK_EVIDENCE"),
            "confidence": {"verified": 0.95, "verified_page_corrected": 0.88,
                           "verified_fuzzy": 0.75, "unverified": 0.10}.get(s, 0.5),
            "reason": reason_map.get(s, ""),
        }

    extracted_findings = [_to_finding(f) for f in trusted_facts]
    verification_report = [_to_verification(f) for f in deduped]

    print(
        f"[verifier] trusted={len(trusted_facts)}, unverified={len(untrusted_facts)}, "
        f"coverage sections={len(section_stats)}"
    )

    return {
        **state,
        "citation_facts": deduped,
        "coverage_report": coverage_report,
        # Feed into existing writer/checkpoint machinery
        "extracted_findings": extracted_findings,
        "verification_report": verification_report,
        # Also keep unverified separate for the frontend
        "unverified_facts": [_to_verification(f) for f in untrusted_facts],
        # Mimic fields the existing snap/response code reads
        "rag_enabled": False,
        "rag_chunk_count": 0,
        "plan": {
            "topic": f"Exhaustive Review: {state.get('query_or_filename', '')}",
            "sub_queries": [f"Section {s['page_range']}" for s in sections[:8]],
        },
        "raw_sources": [],  # not used in exhaustive mode
    }


__all__ = ["exhaustive_extractor_node", "citation_verifier_node"]
