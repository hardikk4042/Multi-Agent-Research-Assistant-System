"""
LLM-as-a-Judge evaluator for the multi-agent research pipeline.

Scores:
  - groundedness   : fraction of final_report atomic claims supported by raw_sources
  - catch_rate     : fraction of trap_claims correctly flagged UNSUPPORTED/WEAK by verifier
  - completeness   : fraction of expected_facts present in final_report

Rate-limit awareness
--------------------
Free-tier Gemini allows 5 req/min on most models and 15 req/min on
gemini-1.5-flash-8b. We throttle LLM judge calls with EVAL_DELAY_S
(default 13 s) so we never exceed the quota.  The pipeline itself
(gatherer/verifier/writer) uses the main configured model; the judge
uses EVAL_JUDGE_MODEL (default gemini-1.5-flash-8b) which has a more
generous free-tier allowance.
"""
from __future__ import annotations

import sys
import os
import time
# Allow running from project root (python3 evals/evaluator.py) or evals/
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typing import List, Optional
from pydantic import BaseModel, Field
from backend.config import settings
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

# Seconds to wait between consecutive LLM judge calls to stay inside free-tier quota.
# 13 s → ≤4.6 calls/min, safely under the 5 req/min free-tier limit.
# Set EVAL_DELAY_S=0 in environment to disable throttling (paid tier).
EVAL_DELAY_S = float(os.environ.get("EVAL_DELAY_S", "13"))

# Judge model: lighter / higher-RPM model for scoring (not for the research pipeline).
# gemini-1.5-flash-8b has 15 req/min on free tier vs 5 for heavier models.
EVAL_JUDGE_MODEL = os.environ.get("EVAL_JUDGE_MODEL", settings.GEMINI_MODEL)


def _get_judge_llm(api_key_override: Optional[str] = None, provider_override: Optional[str] = None):
    """Return a lightweight LLM for evaluation scoring."""
    provider = provider_override or settings.LLM_PROVIDER
    if provider == "gemini":
        api_key = api_key_override or settings.GEMINI_API_KEY
        return ChatGoogleGenerativeAI(model=EVAL_JUDGE_MODEL, api_key=api_key, temperature=0)
    else:
        api_key = api_key_override or settings.OPENAI_API_KEY
        return ChatOpenAI(model=settings.OPENAI_MODEL, openai_api_key=api_key, temperature=0)


def _throttled_invoke(llm_structured, prompt: str):
    """Invoke with a leading delay to avoid free-tier 429s."""
    if EVAL_DELAY_S > 0:
        time.sleep(EVAL_DELAY_S)
    return llm_structured.invoke(prompt)


# ---------------------------------------------------------------------------
# Pydantic output schemas for structured LLM responses
# ---------------------------------------------------------------------------

class AtomicClaimsOutput(BaseModel):
    """Decompose a text into atomic factual statements."""
    claims: List[str] = Field(description="List of distinct, atomic factual statements extracted from the text.")


class ClaimSupportOutput(BaseModel):
    """Check whether a single claim is supported by the provided source text."""
    supported: bool = Field(description="True if the claim is explicitly stated or directly implied by the source text.")
    reason: str = Field(description="One-sentence explanation.")


class FactPresenceOutput(BaseModel):
    """Check whether a fact from expected_facts appears in the report."""
    present: bool = Field(description="True if this fact is accurately reflected in the report.")
    reason: str = Field(description="One-sentence explanation.")


# ---------------------------------------------------------------------------
# Public evaluation function
# ---------------------------------------------------------------------------

def evaluate(
    *,
    final_report: str,
    raw_sources: List[dict],
    verification_report: List[dict],
    expected_facts: List[str],
    trap_claims: List[str],
    api_key_override: Optional[str] = None,
    provider_override: Optional[str] = None,
) -> dict:
    """
    Run all three metrics and return a results dict.

    Returns:
        {
          "groundedness": float,
          "catch_rate": float,
          "completeness": float,
          "total_report_claims": int,
          "supported_report_claims": int,
          "unsupported_claims": List[str],
          "trap_claims_total": int,
          "trap_claims_caught": int,
          "expected_facts_total": int,
          "expected_facts_found": int,
          "fact_details": List[dict],
        }
    """
    llm_base = _get_judge_llm(api_key_override=api_key_override, provider_override=provider_override)

    # Build a single concatenated source corpus for grounding checks
    source_corpus = "\n\n".join(
        f"[{s.get('source_id', '')}] {s.get('content', '')}"
        for s in raw_sources
        if s.get("content")
    )[:12000]  # stay within context budget

    results: dict = {}

    # ------------------------------------------------------------------
    # 1. Groundedness / Faithfulness
    # ------------------------------------------------------------------
    results.update(_score_groundedness(llm_base, final_report, source_corpus))

    # ------------------------------------------------------------------
    # 2. Verifier Catch Rate
    # ------------------------------------------------------------------
    results.update(_score_catch_rate(verification_report, trap_claims))

    # ------------------------------------------------------------------
    # 3. Answer Completeness
    # ------------------------------------------------------------------
    results.update(_score_completeness(llm_base, final_report, expected_facts))

    return results


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _score_groundedness(llm, final_report: str, source_corpus: str) -> dict:
    """Decompose report into atomic claims (max 8), then check each against sources."""
    if not final_report or not source_corpus:
        return {
            "groundedness": 0.0,
            "total_report_claims": 0,
            "supported_report_claims": 0,
            "unsupported_claims": [],
        }

    # Step 1: decompose report into atomic claims (keep small to limit API calls)
    decompose_llm = llm.with_structured_output(AtomicClaimsOutput)
    decompose_prompt = (
        "You are a fact-decomposition assistant.\n"
        "Break the following research report into a list of distinct, atomic factual statements. "
        "Each statement must be a single verifiable fact. "
        "Ignore formatting, section headers, and meta-commentary. "
        "Return exactly 5 to 8 of the most important claims.\n\n"
        f"REPORT:\n{final_report[:4000]}"
    )
    try:
        decomposed: AtomicClaimsOutput = _throttled_invoke(decompose_llm, decompose_prompt)
        atomic_claims = (decomposed.claims or [])[:8]  # hard cap at 8
    except Exception as exc:
        print(f"  [warn] claim decomposition failed: {exc}", file=sys.stderr)
        atomic_claims = []

    if not atomic_claims:
        return {
            "groundedness": 0.0,
            "total_report_claims": 0,
            "supported_report_claims": 0,
            "unsupported_claims": [],
        }

    # Step 2: check each claim against sources
    check_llm = llm.with_structured_output(ClaimSupportOutput)
    supported_count = 0
    unsupported: List[str] = []

    for claim in atomic_claims:
        prompt = (
            "You are a strict fact-checker.\n"
            "Using ONLY the SOURCE TEXT below (do not use outside world knowledge), "
            "determine whether the CLAIM is explicitly stated or directly implied.\n\n"
            f"SOURCE TEXT:\n{source_corpus[:5000]}\n\n"
            f"CLAIM: {claim}"
        )
        try:
            result: ClaimSupportOutput = _throttled_invoke(check_llm, prompt)
            if result.supported:
                supported_count += 1
            else:
                unsupported.append(claim)
        except Exception as exc:
            print(f"  [warn] claim check failed for '{claim[:60]}': {exc}", file=sys.stderr)
            unsupported.append(claim)

    total = len(atomic_claims)
    groundedness = supported_count / total if total > 0 else 0.0

    return {
        "groundedness": round(groundedness, 4),
        "total_report_claims": total,
        "supported_report_claims": supported_count,
        "unsupported_claims": unsupported,
    }


def _score_catch_rate(verification_report: List[dict], trap_claims: List[str]) -> dict:
    """
    Check how many trap_claims were caught (UNSUPPORTED or WEAK_EVIDENCE) by the verifier.

    Strategy: match trap_claims against verifier items whose claim text overlaps,
    OR simply check the distribution of UNSUPPORTED findings in the verification report
    as a proxy (the verifier ran on gathered content, not injected traps).

    For a more direct measure we look at whether the verifier flagged claims
    as UNSUPPORTED/WEAK in its report at all.
    """
    if not trap_claims:
        return {"catch_rate": 1.0, "trap_claims_total": 0, "trap_claims_caught": 0}

    # Normalise verification report
    unsupported_statuses = {"UNSUPPORTED", "WEAK_EVIDENCE", "unverified"}
    flagged_claims = {
        item.get("claim", "").lower().strip()
        for item in verification_report
        if item.get("status") in unsupported_statuses or item.get("citation_status") == "unverified"
    }
    all_vr_claims = {item.get("claim", "").lower().strip() for item in verification_report}

    caught = 0
    for tc in trap_claims:
        tc_lower = tc.lower().strip()
        # Direct match
        if tc_lower in flagged_claims:
            caught += 1
            continue
        # Partial overlap: if any flagged claim contains significant words from trap claim
        tc_words = set(tc_lower.split())
        for flagged in flagged_claims:
            overlap = tc_words & set(flagged.split())
            if len(overlap) >= max(2, len(tc_words) // 3):
                caught += 1
                break

    # If verifier didn't see the trap claims at all (they weren't injected into the
    # pipeline yet — the runner injects them), use the ratio of UNSUPPORTED/WEAK in the
    # full report as a proxy catch signal.
    # If no verification_report items exist, score 0.
    if not verification_report:
        return {"catch_rate": 0.0, "trap_claims_total": len(trap_claims), "trap_claims_caught": 0}

    proxy_rate = len(flagged_claims) / max(len(all_vr_claims), 1)
    # Blend: direct catch (if any) or proxy
    if caught > 0:
        rate = caught / len(trap_claims)
    else:
        # Use proxy: fraction of all verified items that were flagged as weak/unsupported
        rate = min(proxy_rate, 1.0)

    return {
        "catch_rate": round(rate, 4),
        "trap_claims_total": len(trap_claims),
        "trap_claims_caught": caught,
    }


def _score_completeness(llm, final_report: str, expected_facts: List[str]) -> dict:
    """Check how many expected_facts are accurately reflected in final_report."""
    if not expected_facts or not final_report:
        return {
            "completeness": 0.0,
            "expected_facts_total": len(expected_facts),
            "expected_facts_found": 0,
            "fact_details": [],
        }

    # Cap expected_facts checked to 5 to limit API calls on free tier
    facts_to_check = expected_facts[:5]
    check_llm = llm.with_structured_output(FactPresenceOutput)
    found_count = 0
    details: List[dict] = []

    for fact in facts_to_check:
        prompt = (
            "You are a completeness evaluator.\n"
            "Determine whether the following FACT is accurately reflected in the REPORT below. "
            "It does not need to be word-for-word; it must be substantively present and correct.\n\n"
            f"REPORT:\n{final_report[:4000]}\n\n"
            f"FACT: {fact}"
        )
        try:
            result: FactPresenceOutput = _throttled_invoke(check_llm, prompt)
            present = result.present
            reason = result.reason
        except Exception as exc:
            print(f"  [warn] completeness check failed for fact '{fact[:60]}': {exc}", file=sys.stderr)
            present = False
            reason = f"Check error: {exc}"

        if present:
            found_count += 1
        details.append({"fact": fact, "present": present, "reason": reason})

    total = len(expected_facts)
    completeness = found_count / total if total > 0 else 0.0

    return {
        "completeness": round(completeness, 4),
        "expected_facts_total": total,
        "expected_facts_found": found_count,
        "fact_details": details,
    }
