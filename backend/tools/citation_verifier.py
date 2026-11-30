"""Citation verification and fact deduplication for exhaustive review mode.

Three-pass citation check
--------------------------
Pass 1 — Exact substring on the cited page              → ``"verified"``
Pass 2 — Exact substring on a different page (auto-fix) → ``"verified_page_corrected"``
Pass 3 — rapidfuzz partial_ratio ≥ 90 on any page       → ``"verified_fuzzy"``
Default — no match anywhere                             → ``"unverified"``

Deduplication
-------------
Claims whose ``rapidfuzz.fuzz.token_set_ratio`` ≥ 90 are merged.
The surviving fact keeps the highest-priority verification status.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from rapidfuzz import fuzz

# Status priority (highest = best, kept during dedup)
_STATUS_PRIORITY: Dict[str, int] = {
    "verified": 4,
    "verified_page_corrected": 3,
    "verified_fuzzy": 2,
    "unverified": 1,
}

FUZZY_THRESHOLD = 90  # partial_ratio threshold for citation verification
DEDUP_THRESHOLD = 90  # token_set_ratio threshold for claim deduplication


# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------

def _normalize_quotes_dashes(text: str) -> str:
    """Replace typographic quotes and dashes with ASCII equivalents."""
    text = text.replace("\u2018", "'").replace("\u2019", "'")  # '' → '
    text = text.replace("\u201c", '"').replace("\u201d", '"')  # "" → "
    text = text.replace("\u2013", "-").replace("\u2014", "-")  # en/em dash → -
    return text


def normalize(text: str) -> str:
    """Lowercase, collapse whitespace, normalize unicode quotes/dashes.

    Parameters
    ----------
    text:
        Raw string from the PDF or LLM.

    Returns
    -------
    Normalized string ready for substring / fuzzy comparison.
    """
    # Unicode normalization (NFC) first
    text = unicodedata.normalize("NFC", text)
    text = _normalize_quotes_dashes(text)
    text = text.lower()
    text = re.sub(r"\s+", " ", text).strip()
    return text


# ---------------------------------------------------------------------------
# 3-pass citation verification
# ---------------------------------------------------------------------------

def verify_citation(
    quote: str,
    cited_page: int,
    all_pages: List[Dict[str, Any]],
) -> Tuple[str, int]:
    """Verify that a verbatim quote exists in the PDF pages.

    Parameters
    ----------
    quote:
        The LLM-extracted verbatim quote (≤40 words).
    cited_page:
        1-based page number the LLM claimed the quote comes from.
    all_pages:
        Full list of ``PageDict`` from ``exhaustive_parser.parse_pages``.

    Returns
    -------
    (status, corrected_page):
        ``status``         — one of ``"verified"``, ``"verified_page_corrected"``,
                             ``"verified_fuzzy"``, ``"unverified"``.
        ``corrected_page`` — the actual page the quote was found on (or ``cited_page``
                             if not corrected).
    """
    norm_quote = normalize(quote)
    if not norm_quote:
        return "unverified", cited_page

    # Build a lookup by page number
    pages_by_num: Dict[int, str] = {
        p["page"]: normalize(p["text"]) for p in all_pages if not p.get("is_scanned")
    }

    # ── Pass 1: Exact substring on the cited page ─────────────────────────
    cited_text = pages_by_num.get(cited_page, "")
    if cited_text and norm_quote in cited_text:
        return "verified", cited_page

    # ── Pass 2: Exact substring on another page ───────────────────────────
    for page_num, page_text in pages_by_num.items():
        if page_num == cited_page:
            continue
        if norm_quote in page_text:
            return "verified_page_corrected", page_num

    # ── Pass 3: Fuzzy match (partial_ratio ≥ THRESHOLD) ──────────────────
    # First try cited page, then all others
    ordered = []
    if cited_page in pages_by_num:
        ordered.append((cited_page, pages_by_num[cited_page]))
    for page_num, page_text in pages_by_num.items():
        if page_num != cited_page:
            ordered.append((page_num, page_text))

    for page_num, page_text in ordered:
        if not page_text:
            continue
        score = fuzz.partial_ratio(norm_quote, page_text)
        if score >= FUZZY_THRESHOLD:
            return "verified_fuzzy", page_num

    # ── Default ───────────────────────────────────────────────────────────
    return "unverified", cited_page


# ---------------------------------------------------------------------------
# Deduplication
# ---------------------------------------------------------------------------

def deduplicate_facts(facts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merge near-duplicate facts from overlapping sections.

    Two facts are considered duplicates if ``rapidfuzz.fuzz.token_set_ratio``
    of their normalised ``claim`` fields is ≥ DEDUP_THRESHOLD.

    The surviving fact is the one with the highest-priority verification
    status.  Its ``claim`` text is kept as-is (the first occurrence in the
    group).

    Parameters
    ----------
    facts:
        List of fact dicts, each containing at minimum ``claim`` and
        ``status`` fields.

    Returns
    -------
    De-duplicated list of facts (order-preserving for the survivors).
    """
    survivors: List[Dict[str, Any]] = []
    used: List[bool] = [False] * len(facts)

    for i, fact in enumerate(facts):
        if used[i]:
            continue
        group = [fact]
        norm_claim_i = normalize(fact.get("claim", ""))

        for j in range(i + 1, len(facts)):
            if used[j]:
                continue
            norm_claim_j = normalize(facts[j].get("claim", ""))
            if fuzz.token_set_ratio(norm_claim_i, norm_claim_j) >= DEDUP_THRESHOLD:
                group.append(facts[j])
                used[j] = True

        # Pick the fact with the highest status priority
        best = max(group, key=lambda f: _STATUS_PRIORITY.get(f.get("status", "unverified"), 0))
        survivors.append(best)
        used[i] = True

    return survivors


__all__ = ["normalize", "verify_citation", "deduplicate_facts", "FUZZY_THRESHOLD", "DEDUP_THRESHOLD"]
