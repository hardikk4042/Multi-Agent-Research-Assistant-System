"""Pydantic request/response schemas for the Research Assistant API."""
from __future__ import annotations

from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class ResearchRequest(BaseModel):
    topic: str
    llm_provider: Optional[str] = None
    api_key: Optional[str] = None
    tavily_api_key: Optional[str] = None


class ApproveRequest(BaseModel):
    thread_id: str
    edited_findings: Optional[List[Dict]] = None
    reviewer_notes: str = ""
    is_approved: bool = True


class ThreadStatusResponse(BaseModel):
    thread_id: str
    mode: str
    query_or_filename: str
    status: Literal["running", "awaiting_approval", "completed", "failed"]
    plan: Optional[Dict] = None
    raw_sources: List[Dict] = Field(default_factory=list)
    extracted_findings: List[Dict] = Field(default_factory=list)
    verification_report: List[Dict] = Field(default_factory=list)
    final_report: Optional[str] = None
    rag_enabled: bool = False
    rag_chunk_count: int = 0
