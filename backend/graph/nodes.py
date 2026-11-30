"""LangGraph node implementations for the research pipeline.

RAG Architecture (document mode):
  Upload PDF/TXT
      │
      ▼
  [doc_parser]  — extract raw text page-by-page
      │
      ▼
  [vector_store.index_document]  — chunk → embed (all-MiniLM-L6-v2) → ChromaDB
      │
      ▼
  [vector_store.query_collection]  — semantic search per sub-query → top-K chunks
      │
      ▼
  extracted_findings  (grounded in retrieved chunks, not full text)
      │
      ▼
  verifier_node  — cross-check claims against retrieved chunk text
      │
      ▼
  ⏸ HUMAN CHECKPOINT
      │
      ▼
  writer_node  — Gemini writes final report
"""
from __future__ import annotations

import asyncio
import json
import re
import uuid
from typing import Any, Dict, List

from ..config import get_llm
from ..tools.web_search import web_search
from ..tools.doc_parser import doc_parser
from ..tools.vector_store import rag_available, index_document, query_collection


# ---------------------------------------------------------------------------
# Helpers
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


async def _generate_doc_queries(filename: str, preview: str, config: Dict[str, Any] | None = None) -> List[str]:
    """Ask the LLM to generate focused retrieval queries for a document."""
    cfg = config or {}
    cfgurable = cfg.get("configurable", {})
    llm = get_llm(
        api_key_override=cfgurable.get("api_key"),
        provider_override=cfgurable.get("llm_provider"),
    )
    prompt = (
        f"You are analyzing a document called '{filename}'.\n"
        f"Here is a short preview of its content:\n\"\"\"\n{preview[:800]}\n\"\"\"\n\n"
        "Generate exactly 6 specific retrieval queries that would help extract the most important "
        "facts, findings, conclusions, and key data points from this document.\n"
        "Return ONLY valid JSON: {\"queries\": [\"query1\", \"query2\", ...]}"
    )
    try:
        response = await llm.ainvoke([{"role": "user", "content": prompt}])
        raw = response.content.strip().lstrip("```json").lstrip("```").rstrip("```").strip()
        data = json.loads(raw)
        queries = data.get("queries", [])
        if queries:
            return queries[:8]
    except Exception as e:
        print(f"[_generate_doc_queries] fallback: {e}")

    # Fallback: generic document queries
    return [
        "main findings and conclusions",
        "key facts and statistics",
        "recommendations and action items",
        "background and context",
        "methodology and approach",
        "results and outcomes",
    ]


def _split_sentences(text: str, min_len: int = 30) -> List[str]:
    """Split text into clean, meaningful sentences."""
    text = re.sub(r"\s+", " ", text).strip()
    raw = re.split(r"(?<=[.!?])\s+", text)
    out = []
    for s in raw:
        s = s.strip()
        if len(s) >= min_len and not s.startswith("•") and not s.startswith("-"):
            if not s.endswith("."):
                s += "."
            out.append(s)
    return out


def _split_bullets(text: str, min_len: int = 20) -> List[str]:
    """Extract bullet/list items from text."""
    lines = text.split("\n")
    bullets = []
    for line in lines:
        line = line.strip().lstrip("•–-*").strip()
        if len(line) >= min_len:
            if not line.endswith("."):
                line += "."
            bullets.append(line)
    return bullets


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

async def gatherer_node(state: Dict, config: Dict | None = None) -> Dict:
    """
    Gather raw sources and extract meaningful factual findings.

    Research mode: web search → extract sentences per source
    Document mode: parse PDF/TXT → RAG (chunk+embed+query) → retrieve top chunks
                   Falls back to sentence-extraction if RAG libs not installed.
    """
    config = config or {}
    cfgurable = config.get("configurable", {})
    tavily_key = cfgurable.get("tavily_api_key")
    if tavily_key:
        import os
        os.environ["TAVILY_API_KEY"] = tavily_key

    mode = state.get("mode", "research")
    query_or_file = state.get("query_or_filename", "")
    thread_id = state.get("thread_id", str(uuid.uuid4()))
    raw_sources: List[Dict] = []
    findings: List[Dict] = []

    # ── RESEARCH MODE ────────────────────────────────────────────────────────
    if mode == "research":
        plan = await _generate_plan(query_or_file, config)
        sub_queries: List[str] = plan.get("sub_queries", [])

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

        # Extract up to 3 diverse sentences per source
        for src in raw_sources:
            content = (src.get("content") or "").strip()
            title = (src.get("title") or "Source").strip()
            if not content:
                continue

            sentences = _split_sentences(content, min_len=35)
            picks: List[str] = []
            if sentences:
                picks.append(sentences[0])
                if len(sentences) > 2:
                    picks.append(sentences[len(sentences) // 2])
                if len(sentences) > 1:
                    picks.append(sentences[-1])
            else:
                picks.append(f"{title}: {content[:160].strip()}.")

            for claim_text in picks[:3]:
                findings.append({
                    "id": str(uuid.uuid4()),
                    "claim": claim_text,
                    "source_id": src["source_id"],
                    "source_title": title,
                })

        return {
            **state,
            "plan": plan,
            "raw_sources": raw_sources,
            "extracted_findings": findings,
            "rag_enabled": False,
        }

    # ── DOCUMENT MODE (RAG) ──────────────────────────────────────────────────
    else:
        raw_sources = await doc_parser(query_or_file)
        import os
        filename = os.path.basename(query_or_file)
        # Strip UUID prefix from filename if present
        clean_filename = re.sub(r"^[0-9a-f-]{8,}_", "", filename)

        use_rag = rag_available()
        rag_chunk_count = 0

        if use_rag:
            # ── Step 1: Index the document into ChromaDB ─────────────────────
            print(f"[gatherer] RAG: indexing {len(raw_sources)} source page(s) for thread {thread_id[:8]}…")
            loop = asyncio.get_event_loop()
            rag_chunk_count = await loop.run_in_executor(
                None, index_document, thread_id, raw_sources
            )
            print(f"[gatherer] RAG: {rag_chunk_count} chunks indexed")

            # ── Step 2: Generate focused retrieval queries ────────────────────
            # Build a preview from first source
            preview = (raw_sources[0].get("content") or "") if raw_sources else ""
            doc_queries = await _generate_doc_queries(clean_filename, preview, config)
            print(f"[gatherer] RAG: {len(doc_queries)} retrieval queries generated")

            # ── Step 3: Semantic retrieval — top-5 chunks per query ───────────
            seen_chunks: set = set()
            retrieved_chunks: List[Dict] = []

            for q in doc_queries:
                chunks = await loop.run_in_executor(
                    None, query_collection, thread_id, q, 5
                )
                for chunk in chunks:
                    key = chunk["text"][:80]
                    if key not in seen_chunks and chunk["score"] >= 0.15:
                        seen_chunks.add(key)
                        retrieved_chunks.append(chunk)

            print(f"[gatherer] RAG: {len(retrieved_chunks)} unique relevant chunks retrieved")

            # ── Step 4: Extract atomic claims from retrieved chunks ───────────
            for chunk in retrieved_chunks[:30]:  # cap at 30 chunks
                chunk_text = chunk["text"].strip()
                src_id = chunk["source_id"]
                score = chunk["score"]

                # Find matching raw source for metadata
                matching_src = next(
                    (s for s in raw_sources if s["source_id"] == src_id), {}
                )
                page = matching_src.get("page", chunk.get("page", 0))

                # Extract 1-2 sentences from each chunk
                sentences = _split_sentences(chunk_text, min_len=30)
                if sentences:
                    picks = sentences[:2]
                else:
                    # Try bullet items
                    bullets = _split_bullets(chunk_text, min_len=25)
                    picks = bullets[:2] if bullets else [chunk_text[:200].strip() + "."]

                for claim_text in picks:
                    if len(claim_text) >= 30:
                        findings.append({
                            "id": str(uuid.uuid4()),
                            "claim": claim_text,
                            "source_id": src_id,
                            "source_title": clean_filename,
                            "page": page,
                            "rag_score": round(score, 3),
                        })

        else:
            # ── Fallback: sentence-extraction (no ChromaDB) ───────────────────
            print("[gatherer] RAG not available — using sentence extraction fallback")
            for src in raw_sources:
                content = (src.get("content") or "").strip()
                title = src.get("title", "Document")
                if not content:
                    continue

                sections = [p.strip() for p in content.split("\n\n") if len(p.strip()) > 20]
                if not sections:
                    sections = [content]

                section_claims: List[str] = []
                for section in sections:
                    sentences = _split_sentences(section, min_len=25)
                    if sentences:
                        section_claims.extend(sentences[:2])
                    else:
                        bullets = _split_bullets(section, min_len=20)
                        section_claims.extend(bullets[:3])

                seen: set = set()
                unique_claims: List[str] = []
                for c in section_claims:
                    key = c[:60].lower()
                    if key not in seen and len(c) >= 25:
                        seen.add(key)
                        unique_claims.append(c)
                    if len(unique_claims) >= 12:
                        break

                if not unique_claims:
                    for line in content.split("\n"):
                        line = line.strip()
                        if len(line) >= 20:
                            unique_claims.append(line if line.endswith(".") else line + ".")
                        if len(unique_claims) >= 6:
                            break

                for claim_text in unique_claims:
                    findings.append({
                        "id": str(uuid.uuid4()),
                        "claim": claim_text,
                        "source_id": src["source_id"],
                        "source_title": clean_filename,
                    })

        return {
            **state,
            "plan": {
                "topic": f"Document: {clean_filename}",
                "sub_queries": ["RAG Document Extraction & Verification"],
            },
            "raw_sources": raw_sources,
            "extracted_findings": findings,
            "rag_enabled": use_rag,
            "rag_chunk_count": rag_chunk_count,
        }


async def verifier_node(state: Dict, config: Dict | None = None) -> Dict:
    """
    Cross-check every extracted finding against its source content.

    For RAG findings: uses the rag_score (semantic similarity) as an additional
    signal alongside keyword overlap — claims retrieved with high similarity are
    trusted more strongly.
    """
    findings = state.get("extracted_findings", [])
    sources_by_id = {s["source_id"]: s for s in state.get("raw_sources", [])}
    rag_enabled = state.get("rag_enabled", False)
    report = []

    # Build human-readable source labels
    source_labels: Dict[str, str] = {}
    for idx, src in enumerate(state.get("raw_sources", []), 1):
        raw_title = (src.get("title") or "").strip()
        clean = re.sub(r"^[0-9a-f-]{8,}_", "", raw_title)
        source_labels[src["source_id"]] = clean or f"Source {idx}"

    stopwords = {
        "this", "that", "with", "from", "have", "more", "also", "their",
        "will", "some", "what", "which", "been", "were", "into", "over",
        "they", "them", "then", "than", "when", "just",
    }

    for f in findings:
        src = sources_by_id.get(f["source_id"], {})
        content = (src.get("content") or "").lower()
        claim = (f.get("claim") or "").lower()
        rag_score = f.get("rag_score")  # Present only for RAG-retrieved findings
        src_label = source_labels.get(f["source_id"], "source")

        # Word overlap check
        claim_words = [
            w.strip(".,;:\"'()[]{}!?")
            for w in claim.split()
            if len(w.strip(".,;:\"'()[]{}!?")) > 3
            and w.strip(".,;:\"'()[]{}!?") not in stopwords
        ]

        if claim in content:
            status = "VERIFIED"
            confidence = 0.95
            reason = f"Direct match found in {src_label}."
        elif rag_score is not None:
            # RAG path: semantic similarity is primary signal
            # Boost confidence using both rag_score and keyword overlap
            keyword_ratio = 0.0
            if claim_words:
                matched = sum(1 for w in claim_words if w in content)
                keyword_ratio = matched / len(claim_words)

            combined_score = 0.6 * rag_score + 0.4 * keyword_ratio

            if combined_score >= 0.55 or rag_score >= 0.70:
                status = "VERIFIED"
                confidence = round(min(0.65 + combined_score * 0.35, 0.97), 2)
                if rag_score >= 0.80:
                    reason = (f"High semantic similarity ({int(rag_score*100)}%) with {src_label} "
                              f"— claim strongly supported by retrieved context.")
                else:
                    reason = (f"Good semantic match ({int(rag_score*100)}%) with {src_label} "
                              f"and {int(keyword_ratio*100)}% keyword overlap.")
            elif combined_score >= 0.30 or rag_score >= 0.40:
                status = "WEAK_EVIDENCE"
                confidence = 0.55
                reason = (f"Moderate semantic similarity ({int(rag_score*100)}%) with {src_label} "
                          f"— claim partially supported but needs stronger evidence.")
            else:
                status = "UNSUPPORTED"
                confidence = 0.25
                reason = (f"Low semantic similarity ({int(rag_score*100)}%) — "
                          f"claim not well-supported by retrieved content from {src_label}.")
        elif claim_words:
            # Non-RAG path: keyword overlap only
            matched = sum(1 for w in claim_words if w in content)
            ratio = matched / len(claim_words)
            if ratio >= 0.45:
                status = "VERIFIED"
                confidence = round(min(0.70 + ratio * 0.25, 0.95), 2)
                if ratio >= 0.90:
                    reason = f"Strong evidence in {src_label} ({int(ratio*100)}% of key terms matched)."
                elif ratio >= 0.70:
                    reason = f"Good corroboration in {src_label} ({int(ratio*100)}% key term overlap)."
                else:
                    reason = f"Supported by {src_label} ({int(ratio*100)}% keyword match)."
            elif ratio >= 0.20:
                status = "WEAK_EVIDENCE"
                confidence = 0.55
                reason = f"Partial match in {src_label} — only {int(ratio*100)}% of key terms found."
            else:
                status = "UNSUPPORTED"
                confidence = 0.20
                reason = f"Claim not found in {src_label} — insufficient keyword overlap ({int(ratio*100)}%)."
        else:
            status = "WEAK_EVIDENCE"
            confidence = 0.50
            reason = f"Could not verify — {src_label} has limited extractable text."

        report.append({
            "id": f["id"],
            "claim": f["claim"],
            "source_id": f["source_id"],
            "source_title": source_labels.get(f["source_id"], ""),
            "page": f.get("page"),
            "rag_score": rag_score,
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

    # Prefer VERIFIED findings; fall back gracefully
    verified = [r for r in state.get("verification_report", []) if r.get("status") == "VERIFIED"]
    if not verified:
        verified = [r for r in state.get("verification_report", [])
                    if r.get("status") in ("VERIFIED", "WEAK_EVIDENCE")]
    if not verified:
        verified = state.get("verification_report", [])

    rag_enabled = state.get("rag_enabled", False)

    bullet_points = "\n".join(
        [f"- {v.get('claim')} [Source: {v.get('source_title') or v.get('source_id', '')[:8]}"
         + (f", p.{v['page']}" if v.get('page') else "")
         + (f", similarity={v['rag_score']:.2f}" if v.get('rag_score') else "")
         + "]"
         for v in verified]
    )
    feedback = state.get("human_feedback", "")
    query_title = state.get("query_or_filename", "Research Topic")
    mode = state.get("mode", "research")

    retrieval_note = (
        "\n\nNote: Findings were retrieved using semantic vector search (RAG with all-MiniLM-L6-v2 embeddings + ChromaDB)."
        if rag_enabled else ""
    )

    if mode == "document":
        section3 = "## Key Extracted Findings (retrieved via semantic search)"
        section4 = "## Summary & Recommendations"
    else:
        section3 = "## Key Verified Insights"
        section4 = "## Strategic Recommendations / Outlook"

    prompt = (
        f"You are a professional report writer.\n"
        f"Produce an executive {'document analysis' if mode == 'document' else 'research'} report on: '{query_title}'.{retrieval_note}\n\n"
        f"Structure your response in GitHub-flavored Markdown:\n"
        f"1. # Title\n"
        f"2. ## Executive Summary\n"
        f"3. {section3} (synthesize the verified facts below into clear thematic paragraphs)\n"
        f"4. {section4}\n\n"
        f"Verified Facts:\n{bullet_points}\n\n"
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
            title = re.sub(r"^[0-9a-f-]{8,}_", "", src.get("title") or f"Source {i}")
            url = src.get("url") or ""
            if url:
                refs += f"{i}. [{title}]({url})\n"
            else:
                refs += f"{i}. {title} (Page {src.get('page', 1)})\n"
        if rag_enabled:
            refs += f"\n> 🔍 *Document retrieved and indexed via RAG: {state.get('rag_chunk_count', 0)} chunks stored in ChromaDB*\n"
        report_md += refs

    return {**state, "final_report": report_md}


__all__ = ["gatherer_node", "verifier_node", "writer_node"]
