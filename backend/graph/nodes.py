"""LangGraph node implementations for the research pipeline."""
from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any, Dict, List

from ..config import get_llm
from ..tools.web_search import web_search
from ..tools.doc_parser import doc_parser


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

async def _generate_plan(topic: str, config: Dict[str, Any] | None = None) -> Dict:
    cfg = config or {}
    cfgurable = cfg.get("configurable", {})
    llm = get_llm(
        api_key_override=cfgurable.get("api_key"),
        provider_override=cfgurable.get("llm_provider"),
    )
    prompt = (
        f"You are a research planner. Generate exactly four concise web search sub-queries "
        f"to thoroughly explore the topic: '{topic}'. "
        "Return ONLY valid JSON with a single key 'sub_queries' containing a list of strings."
    )
    try:
        response = await llm.ainvoke([{"role": "user", "content": prompt}])
        raw = response.content.strip().lstrip("```json").lstrip("```").rstrip("```").strip()
        data = json.loads(raw)
        if not data.get("sub_queries"):
            raise ValueError("Empty sub_queries")
    except Exception as e:
        print(f"[_generate_plan] plan generation fallback: {e}")
        data = {
            "sub_queries": [
                f"{topic} overview and core principles",
                f"{topic} key developments and applications",
                f"{topic} challenges and limitations",
                f"{topic} future outlook and impact",
            ]
        }
    return data


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

async def gatherer_node(state: Dict, config: Dict | None = None) -> Dict:
    """Gather raw sources and extract meaningful factual findings."""
    config = config or {}
    cfgurable = config.get("configurable", {})
    tavily_key = cfgurable.get("tavily_api_key")
    if tavily_key:
        import os
        os.environ["TAVILY_API_KEY"] = tavily_key

    mode = state.get("mode", "research")
    query_or_file = state.get("query_or_filename", "")
    raw_sources: List[Dict] = []
    findings: List[Dict] = []

    if mode == "research":
        plan = await _generate_plan(query_or_file, config)
        sub_queries: List[str] = plan.get("sub_queries", [])
        
        # Run searches concurrently
        search_tasks = [web_search(q, max_results=3) for q in sub_queries]
        results = await asyncio.gather(*search_tasks, return_exceptions=True)
        
        seen_urls = set()
        for res in results:
            if isinstance(res, Exception) or not res:
                continue
            for item in res:
                url = item.get("url", "")
                if url and url in seen_urls:
                    continue
                if url:
                    seen_urls.add(url)
                raw_sources.append(item)

        # Extract substantive claims from gathered sources
        for src in raw_sources:
            content = (src.get("content") or "").strip()
            title = (src.get("title") or "Source").strip()
            if not content:
                continue
            
            # Extract first complete sentences as factual claims
            sentences = [s.strip() for s in content.replace("\n", " ").split(". ") if len(s.strip()) > 25]
            if sentences:
                claim_text = sentences[0]
                if not claim_text.endswith("."):
                    claim_text += "."
            else:
                claim_text = f"{title}: {content[:140]}..."

            findings.append({
                "id": str(uuid.uuid4()),
                "claim": claim_text,
                "source_id": src["source_id"],
            })

        return {**state, "plan": plan, "raw_sources": raw_sources, "extracted_findings": findings}

    else:
        # Document mode
        raw_sources = await doc_parser(query_or_file)
        for src in raw_sources:
            content = (src.get("content") or "").strip()
            title = src.get("title", "Document")
            page = src.get("page", 0)
            if not content:
                continue

            # Split document content into meaningful sections/sentences
            paragraphs = [p.strip() for p in content.split("\n\n") if len(p.strip()) > 30]
            if not paragraphs:
                paragraphs = [p.strip() for p in content.split(". ") if len(p.strip()) > 25]

            # Select up to 4 key statements per document page/chunk
            for p in paragraphs[:4]:
                first_sent = p.split(". ")[0].strip()
                claim_text = first_sent if first_sent.endswith(".") else first_sent + "."
                if len(claim_text) < 20:
                    claim_text = p[:150].strip() + ("." if not p.strip().endswith(".") else "")

                findings.append({
                    "id": str(uuid.uuid4()),
                    "claim": claim_text,
                    "source_id": src["source_id"],
                })

        return {
            **state,
            "plan": {"topic": f"Document: {query_or_file}", "sub_queries": ["Document Extraction & Verification"]},
            "raw_sources": raw_sources,
            "extracted_findings": findings,
        }


async def verifier_node(state: Dict, config: Dict | None = None) -> Dict:
    """Cross-check every extracted finding against its source content."""
    findings = state.get("extracted_findings", [])
    sources_by_id = {s["source_id"]: s for s in state.get("raw_sources", [])}
    report = []

    for f in findings:
        src = sources_by_id.get(f["source_id"], {})
        content = (src.get("content") or "").lower()
        claim = (f.get("claim") or "").lower()

        # Word overlap verification (excluding common stopwords)
        stopwords = {"this", "that", "with", "from", "have", "more", "also", "their", "will", "some", "what", "which"}
        claim_words = [
            w.strip(".,;:\"'()[]{}!?") 
            for w in claim.split() 
            if len(w.strip(".,;:\"'()[]{}!?")) > 3 and w.strip(".,;:\"'()[]{}!?") not in stopwords
        ]

        if claim in content:
            status = "VERIFIED"
            confidence = 0.95
            reason = "Exact match verified in source text."
        elif claim_words:
            matched = sum(1 for w in claim_words if w in content)
            ratio = matched / len(claim_words)
            if ratio >= 0.45:
                status = "VERIFIED"
                confidence = round(min(0.70 + ratio * 0.25, 0.95), 2)
                reason = f"Corroborated by source text ({int(ratio * 100)}% keyword match)."
            elif ratio >= 0.20:
                status = "WEAK_EVIDENCE"
                confidence = 0.55
                reason = f"Partial support found in source ({int(ratio * 100)}% keyword match)."
            else:
                status = "UNSUPPORTED"
                confidence = 0.20
                reason = "Claim not substantiated by available source text."
        else:
            status = "WEAK_EVIDENCE"
            confidence = 0.50
            reason = "Limited source context available to verify claim."

        report.append({
            "id": f["id"],
            "claim": f["claim"],
            "source_id": f["source_id"],
            "status": status,
            "confidence": confidence,
            "reason": reason,
        })

    return {**state, "verification_report": report}


async def writer_node(state: Dict, config: Dict | None = None) -> Dict:
    """Compose the final Markdown report using verified findings + reviewer feedback."""
    config = config or {}
    cfgurable = config.get("configurable", {})
    llm = get_llm(
        api_key_override=cfgurable.get("api_key"),
        provider_override=cfgurable.get("llm_provider"),
    )
    
    # Prefer VERIFIED findings; fall back to all approved findings if needed
    verified = [r for r in state.get("verification_report", []) if r.get("status") == "VERIFIED"]
    if not verified:
        verified = [r for r in state.get("verification_report", []) if r.get("status") in ("VERIFIED", "WEAK_EVIDENCE")]
    if not verified:
        verified = state.get("verification_report", [])

    bullet_points = "\n".join(
        [f"- {v.get('claim')} [Source: {v.get('source_id', '')[:8]}]" for v in verified]
    )
    feedback = state.get("human_feedback", "")
    query_title = state.get("query_or_filename", "Research Topic")

    prompt = (
        f"You are a professional research report writer.\n"
        f"Produce an executive research report on: '{query_title}'.\n\n"
        f"Structure your response in GitHub-flavored Markdown:\n"
        f"1. # Title\n"
        f"2. ## Executive Summary\n"
        f"3. ## Key Verified Insights (synthesize the verified bullet points below into clear thematic paragraphs or bullets)\n"
        f"4. ## Strategic Recommendations / Outlook\n\n"
        f"Verified Bullet Points from Ingestion:\n{bullet_points}\n\n"
        f"Reviewer Instructions/Feedback:\n{feedback if feedback else 'None provided.'}\n\n"
        "Return ONLY the markdown document."
    )
    
    response = await llm.ainvoke([{"role": "user", "content": prompt}])
    report_md = response.content.strip()

    # Append References section
    raw_sources = state.get("raw_sources", [])
    if raw_sources:
        refs = "\n\n## References & Sources\n"
        for i, src in enumerate(raw_sources[:10], 1):
            title = src.get("title") or f"Source {i}"
            url = src.get("url") or ""
            if url:
                refs += f"{i}. [{title}]({url})\n"
            else:
                refs += f"{i}. {title} (Page/Section: {src.get('page', 1)})\n"
        report_md += refs

    return {**state, "final_report": report_md}


__all__ = ["gatherer_node", "verifier_node", "writer_node"]
