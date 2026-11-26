"""Web search tool supporting Tavily and DuckDuckGo with mock fallback.
Returns a list of normalized source dicts:
    {
        "source_id": str,
        "title": str,
        "url": str,
        "content": str,
    }
"""
import os
import uuid
import asyncio
from typing import List, Dict

async def _mock_search(query: str, max_results: int = 5) -> List[Dict]:
    """Return deterministic mock results for a query if all searches fail."""
    results = []
    for i in range(1, max_results + 1):
        results.append({
            "source_id": str(uuid.uuid4()),
            "title": f"Overview of {query} (Source {i})",
            "url": f"https://example.com/research/{query.replace(' ', '-').lower()}/{i}",
            "content": f"{query} is a critical topic in modern technology and scientific research. Multiple studies emphasize key advancements, practical applications, and ongoing innovation in {query}.",
        })
    return results

def _sync_ddg_search(query: str, max_results: int = 4) -> List[Dict]:
    """Synchronous DuckDuckGo search function to run in executor."""
    try:
        from duckduckgo_search import DDGS
        with DDGS() as ddgs:
            raw = list(ddgs.text(query, max_results=max_results))
            normalized = []
            for r in raw:
                body = r.get("body") or r.get("snippet") or ""
                if body:
                    normalized.append({
                        "source_id": str(uuid.uuid4()),
                        "title": r.get("title") or query,
                        "url": r.get("href") or r.get("link") or "",
                        "content": body,
                    })
            return normalized
    except Exception as e:
        print(f"[web_search] DuckDuckGo search error: {e}")
        return []

async def web_search(query: str, max_results: int = 4) -> List[Dict]:
    """Perform a web search via Tavily (if API key available), DuckDuckGo, or mock fallback.
    Returns normalized source dicts expected by the graph.
    """
    tavily_key = os.getenv("TAVILY_API_KEY", "").strip()
    
    # 1. Try Tavily if configured
    if tavily_key and not tavily_key.startswith("tvly-..."):
        try:
            from tavily import AsyncTavilyClient
            client = AsyncTavilyClient(api_key=tavily_key)
            raw = await client.search(query, max_results=max_results, search_depth="basic")
            normalized = []
            for r in raw.get("results", []):
                normalized.append({
                    "source_id": str(uuid.uuid4()),
                    "title": r.get("title", ""),
                    "url": r.get("url", ""),
                    "content": r.get("content", ""),
                })
            if normalized:
                return normalized
        except Exception as e:
            print(f"[web_search] Tavily error: {e} – trying DuckDuckGo")

    # 2. Try DuckDuckGo live web search (no API key needed!)
    try:
        loop = asyncio.get_event_loop()
        ddg_results = await loop.run_in_executor(None, _sync_ddg_search, query, max_results)
        if ddg_results:
            return ddg_results
    except Exception as e:
        print(f"[web_search] DDG execution error: {e}")

    # 3. Fallback to mock data if offline or blocked
    return await _mock_search(query, max_results)
