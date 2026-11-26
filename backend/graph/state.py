"""State definitions for the research LangGraph.
We use TypedDict for static typing and runtime clarity.
"""
from typing import TypedDict, Literal, List, Dict

class ResearchState(TypedDict, total=False):
    thread_id: str
    mode: Literal["research", "document"]
    query_or_filename: str
    raw_sources: List[Dict]
    plan: Dict
    extracted_findings: List[Dict]
    verification_report: List[Dict]
    human_feedback: str
    is_approved: bool
    final_report: str
