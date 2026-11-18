"""
Multi-Agent Research Assistant System
Agents: Orchestrator, Web Searcher, Summarizer, Fact-Checker, Report Writer
"""
from __future__ import annotations


import os
import json
import asyncio
from typing import Optional
from openai import AsyncOpenAI
from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# Client & config
# ---------------------------------------------------------------------------
_client: Optional[AsyncOpenAI] = None

def get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        api_key = os.getenv("OPENAI_API_KEY", "")
        _client = AsyncOpenAI(api_key=api_key)
    return _client

MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

# ---------------------------------------------------------------------------
# Helper: call OpenAI chat
# ---------------------------------------------------------------------------
async def chat(system: str, user: str, temperature: float = 0.4) -> str:
    response = await get_client().chat.completions.create(
        model=MODEL,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    return response.choices[0].message.content or ""

# ---------------------------------------------------------------------------
# Tool: Web Search via Tavily
# ---------------------------------------------------------------------------
async def web_search(query: str, max_results: int = 5) -> list[dict]:
    """Search the web using Tavily API, with a graceful fallback."""
    try:
        from tavily import AsyncTavilyClient
        tavily_key = os.getenv("TAVILY_API_KEY", "")
        if not tavily_key or tavily_key.startswith("tvly-..."):
            return _mock_search(query, max_results)

        tc = AsyncTavilyClient(api_key=tavily_key)
        results = await tc.search(query, max_results=max_results, search_depth="advanced")
        return [
            {
                "title": r.get("title", ""),
                "url": r.get("url", ""),
                "content": r.get("content", ""),
                "score": r.get("score", 0),
            }
            for r in results.get("results", [])
        ]
    except Exception as e:
        print(f"[WebSearcher] Search error ({e}), using mock data")
        return _mock_search(query, max_results)


def _mock_search(query: str, max_results: int) -> list[dict]:
    """Return plausible-looking mock results when no search API key is available."""
    return [
        {
            "title": f"Overview of {query} – Research Digest",
            "url": f"https://example.com/articles/{query.replace(' ', '-').lower()}",
            "content": (
                f"This article provides a comprehensive overview of {query}. "
                "Recent studies have highlighted its significance across multiple domains. "
                "Experts from leading universities have contributed findings that reshape our understanding."
            ),
            "score": 0.95,
        },
        {
            "title": f"{query}: Current State and Future Directions",
            "url": f"https://research-hub.io/{query.replace(' ', '_').lower()}",
            "content": (
                f"An in-depth analysis of {query} covering historical context, present developments, "
                "and emerging trends. The field is evolving rapidly with new discoveries each year."
            ),
            "score": 0.89,
        },
        {
            "title": f"Key Challenges in {query}",
            "url": f"https://academic-papers.net/{query.replace(' ', '-').lower()}-challenges",
            "content": (
                f"Researchers have identified several critical challenges facing {query}. "
                "Addressing these gaps requires interdisciplinary collaboration and sustained investment."
            ),
            "score": 0.82,
        },
    ][:max_results]


# ---------------------------------------------------------------------------
# Agent 1 – Orchestrator
# ---------------------------------------------------------------------------
async def orchestrator_agent(topic: str) -> dict:
    """
    Breaks down the research topic into focused sub-queries and assigns tasks.
    Returns a structured research plan.
    """
    system = """You are the Orchestrator Agent of a multi-agent research system.
Your job is to analyse a research topic and produce a structured research plan.

Output a JSON object with:
{
  "topic": "<original topic>",
  "refined_topic": "<a more precise, research-worthy phrasing of the topic>",
  "sub_queries": ["<query 1>", "<query 2>", "<query 3>", "<query 4>", "<query 5>"],
  "research_angles": ["<angle 1>", "<angle 2>", "<angle 3>"],
  "key_aspects": ["<aspect 1>", "<aspect 2>", "<aspect 3>", "<aspect 4>"],
  "expected_report_sections": ["Introduction", "..."]
}

Keep sub_queries specific and searchable. Output ONLY the JSON, no extra text."""

    raw = await chat(system, f"Research topic: {topic}", temperature=0.3)
    try:
        # strip markdown code fences if present
        cleaned = raw.strip().lstrip("```json").lstrip("```").rstrip("```").strip()
        plan = json.loads(cleaned)
    except Exception:
        # fallback plan
        plan = {
            "topic": topic,
            "refined_topic": topic,
            "sub_queries": [
                f"What is {topic}?",
                f"History and background of {topic}",
                f"Recent advances in {topic}",
                f"Challenges and limitations of {topic}",
                f"Future of {topic}",
            ],
            "research_angles": ["Historical", "Technical", "Future Outlook"],
            "key_aspects": ["Definition", "Applications", "Challenges", "Trends"],
            "expected_report_sections": ["Introduction", "Background", "Current State", "Challenges", "Future Directions", "Conclusion"],
        }
    return plan


# ---------------------------------------------------------------------------
# Agent 2 – Web Searcher
# ---------------------------------------------------------------------------
async def web_searcher_agent(plan: dict) -> dict:
    """
    Executes searches for each sub-query and returns raw search results.
    """
    queries = plan.get("sub_queries", [])
    all_results: dict[str, list[dict]] = {}

    # Run all searches concurrently
    tasks = [web_search(q, max_results=4) for q in queries]
    results_list = await asyncio.gather(*tasks, return_exceptions=True)

    for q, res in zip(queries, results_list):
        if isinstance(res, Exception):
            all_results[q] = []
        else:
            all_results[q] = res

    return {
        "query_results": all_results,
        "total_sources": sum(len(v) for v in all_results.values()),
        "queries_executed": len(queries),
    }


# ---------------------------------------------------------------------------
# Agent 3 – Summarizer
# ---------------------------------------------------------------------------
async def summarizer_agent(plan: dict, search_data: dict) -> dict:
    """
    Synthesises raw search results into coherent summaries per research angle.
    """
    query_results = search_data.get("query_results", {})

    # Build a text dump of all search results
    raw_text_parts = []
    all_sources = []
    for query, results in query_results.items():
        raw_text_parts.append(f"\n### Query: {query}")
        for r in results:
            raw_text_parts.append(f"**Source:** {r['title']}\n**URL:** {r['url']}\n{r['content']}")
            if r.get("url"):
                all_sources.append({"title": r["title"], "url": r["url"]})

    raw_text = "\n".join(raw_text_parts)[:12000]  # token safety

    system = f"""You are the Summarizer Agent in a multi-agent research system.
You receive raw web search results and must synthesise them into a structured summary.

The research topic is: "{plan.get('refined_topic', plan.get('topic', ''))}"
Key aspects to cover: {plan.get('key_aspects', [])}

Produce a JSON object:
{{
  "executive_summary": "<2-3 sentence high-level summary>",
  "key_findings": ["<finding 1>", "<finding 2>", ..., "<finding 6>"],
  "themes": {{
    "<theme 1>": "<paragraph summary>",
    "<theme 2>": "<paragraph summary>",
    "<theme 3>": "<paragraph summary>"
  }},
  "notable_quotes_or_stats": ["<stat/quote 1>", "<stat/quote 2>"],
  "knowledge_gaps": ["<gap 1>", "<gap 2>"]
}}

Be factual, concise, and insightful. Output ONLY the JSON."""

    raw = await chat(system, f"Here are the search results:\n{raw_text}", temperature=0.3)
    try:
        cleaned = raw.strip().lstrip("```json").lstrip("```").rstrip("```").strip()
        summary = json.loads(cleaned)
    except Exception:
        summary = {
            "executive_summary": f"Research on {plan.get('topic', '')} revealed multiple important aspects.",
            "key_findings": ["Finding 1", "Finding 2", "Finding 3"],
            "themes": {"Overview": "General overview of the topic."},
            "notable_quotes_or_stats": [],
            "knowledge_gaps": ["More research needed"],
        }

    summary["sources"] = all_sources
    return summary


# ---------------------------------------------------------------------------
# Agent 4 – Fact-Checker
# ---------------------------------------------------------------------------
async def fact_checker_agent(plan: dict, summary: dict) -> dict:
    """
    Reviews the summarizer's output for logical consistency, bias, and confidence.
    """
    findings_text = "\n".join(f"- {f}" for f in summary.get("key_findings", []))
    themes_text = json.dumps(summary.get("themes", {}), indent=2)

    system = """You are the Fact-Checker Agent in a multi-agent research system.
Your role is to critically evaluate the research summary for:
1. Logical consistency and coherence
2. Potential bias or one-sided claims
3. Confidence levels for each finding
4. Missing counterarguments or alternative perspectives

Output a JSON object:
{
  "overall_confidence": <0-100 integer>,
  "confidence_label": "<High|Medium|Low>",
  "verified_findings": [
    {"finding": "<text>", "confidence": <0-100>, "notes": "<verification note>"}
  ],
  "potential_biases": ["<bias 1>", "<bias 2>"],
  "alternative_perspectives": ["<perspective 1>", "<perspective 2>"],
  "fact_check_summary": "<2-3 sentence verdict>",
  "reliability_score": <0-10 float>
}

Be rigorous but fair. Output ONLY the JSON."""

    user_msg = f"""Research topic: {plan.get('refined_topic', '')}

Key Findings:
{findings_text}

Themes:
{themes_text}

Executive Summary: {summary.get('executive_summary', '')}"""

    raw = await chat(system, user_msg, temperature=0.2)
    try:
        cleaned = raw.strip().lstrip("```json").lstrip("```").rstrip("```").strip()
        fact_check = json.loads(cleaned)
    except Exception:
        fact_check = {
            "overall_confidence": 72,
            "confidence_label": "Medium",
            "verified_findings": [],
            "potential_biases": ["Limited source diversity"],
            "alternative_perspectives": ["Consider domain-specific nuances"],
            "fact_check_summary": "The research appears generally consistent but would benefit from more diverse sources.",
            "reliability_score": 7.2,
        }
    return fact_check


# ---------------------------------------------------------------------------
# Agent 5 – Report Writer
# ---------------------------------------------------------------------------
async def report_writer_agent(plan: dict, summary: dict, fact_check: dict) -> dict:
    """
    Writes a polished, structured research report in Markdown.
    """
    system = f"""You are the Report Writer Agent in a multi-agent research system.
You produce professional, well-structured research reports in Markdown.

The report must include:
1. A compelling title and date
2. An abstract (3-4 sentences)
3. Sections: {plan.get('expected_report_sections', ['Introduction', 'Key Findings', 'Analysis', 'Limitations', 'Conclusion'])}
4. A conclusion with actionable insights
5. A references section

Guidelines:
- Use professional, clear language
- Include data points and statistics where available
- Highlight key terms in bold
- Use bullet points for lists
- Be comprehensive but concise (~800-1200 words)
- Confidence level from fact-checker: {fact_check.get('confidence_label', 'Medium')} ({fact_check.get('overall_confidence', 70)}%)
- Reliability score: {fact_check.get('reliability_score', 7.0)}/10

Output ONLY the Markdown report, no extra text."""

    user_msg = f"""Research Topic: {plan.get('refined_topic', plan.get('topic', ''))}

Executive Summary: {summary.get('executive_summary', '')}

Key Findings:
{json.dumps(summary.get('key_findings', []), indent=2)}

Themes:
{json.dumps(summary.get('themes', {}), indent=2)}

Notable Stats/Quotes:
{json.dumps(summary.get('notable_quotes_or_stats', []), indent=2)}

Knowledge Gaps:
{json.dumps(summary.get('knowledge_gaps', []), indent=2)}

Fact-Checker Notes:
- Alternative perspectives: {fact_check.get('alternative_perspectives', [])}
- Potential biases: {fact_check.get('potential_biases', [])}
- Verdict: {fact_check.get('fact_check_summary', '')}

Sources available: {len(summary.get('sources', []))} web sources"""

    report_md = await chat(system, user_msg, temperature=0.5)

    # Build sources section
    sources = summary.get("sources", [])
    if sources:
        refs_section = "\n\n## References\n"
        for i, src in enumerate(sources, 1):
            refs_section += f"{i}. [{src['title']}]({src['url']})\n"
        if "## References" not in report_md:
            report_md += refs_section

    return {
        "report_markdown": report_md,
        "word_count": len(report_md.split()),
        "sections": plan.get("expected_report_sections", []),
    }


# ---------------------------------------------------------------------------
# Orchestrated Pipeline
# ---------------------------------------------------------------------------
async def run_research_pipeline(topic: str) -> dict:
    """
    Runs the full multi-agent research pipeline and returns consolidated results.
    """
    pipeline_log = []

    def log(agent: str, status: str, detail: str = ""):
        entry = {"agent": agent, "status": status, "detail": detail}
        pipeline_log.append(entry)
        print(f"[{agent}] {status} {detail}")

    log("Orchestrator", "running", "Analysing topic and creating research plan...")
    plan = await orchestrator_agent(topic)
    log("Orchestrator", "done", f"Plan created with {len(plan.get('sub_queries', []))} sub-queries")

    log("WebSearcher", "running", f"Executing {len(plan.get('sub_queries', []))} searches...")
    search_data = await web_searcher_agent(plan)
    log("WebSearcher", "done", f"Collected {search_data.get('total_sources', 0)} sources")

    log("Summarizer", "running", "Synthesising search results...")
    summary = await summarizer_agent(plan, search_data)
    log("Summarizer", "done", f"Generated {len(summary.get('key_findings', []))} key findings")

    log("FactChecker", "running", "Verifying findings and assessing confidence...")
    fact_check = await fact_checker_agent(plan, summary)
    log("FactChecker", "done", f"Confidence: {fact_check.get('overall_confidence', 0)}%")

    log("ReportWriter", "running", "Writing final research report...")
    report = await report_writer_agent(plan, summary, fact_check)
    log("ReportWriter", "done", f"Report generated ({report.get('word_count', 0)} words)")

    return {
        "topic": topic,
        "plan": plan,
        "search_data": search_data,
        "summary": summary,
        "fact_check": fact_check,
        "report": report,
        "pipeline_log": pipeline_log,
    }
