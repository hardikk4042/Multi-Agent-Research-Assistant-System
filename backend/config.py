"""Backend configuration using pydantic-settings.
Loads environment variables from .env and provides a helper to get the appropriate LLM client per request.
"""
import os
from typing import Optional, Literal
from pydantic import Field
from pydantic_settings import BaseSettings

from langchain_openai import ChatOpenAI
from langchain_google_genai import ChatGoogleGenerativeAI

class Settings(BaseSettings):
    LLM_PROVIDER: Literal["openai", "gemini"] = Field(default="gemini", description="Which LLM provider to use (gemini or openai)")
    OPENAI_API_KEY: Optional[str] = None
    GEMINI_API_KEY: Optional[str] = None
    TAVILY_API_KEY: Optional[str] = None
    OPENAI_MODEL: str = Field(default="gpt-4o-mini", description="Default OpenAI model")
    GEMINI_MODEL: str = Field(default="gemini-3.5-flash-lite", description="Default Gemini model (active free-tier)")

    # ── Exhaustive Document Review settings ───────────────────────────────────
    EXHAUSTIVE_SECTION_SIZE: int = Field(default=4, description="Pages per section for exhaustive mode")
    EXHAUSTIVE_OVERLAP: int = Field(default=1, description="Overlap pages between consecutive sections")
    EXHAUSTIVE_CONCURRENCY: int = Field(default=4, description="Max concurrent Gemini calls during fact extraction")
    EXHAUSTIVE_MAX_RETRIES: int = Field(default=3, description="Max JSON parse retries per section before marking failed")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

# singleton Settings instance – loaded once per process
settings = Settings()

def get_llm(api_key_override: Optional[str] = None, provider_override: Optional[Literal["openai", "gemini"]] = None):
    """Return a LangChain chat model instance based on request‑time overrides.
    Does **not** mutate os.environ; instead passes the API key directly to the client.
    """
    provider = provider_override or settings.LLM_PROVIDER
    if provider == "openai":
        api_key = api_key_override or settings.OPENAI_API_KEY
        if not api_key:
            raise ValueError("OpenAI API key not configured")
        return ChatOpenAI(model=settings.OPENAI_MODEL, openai_api_key=api_key)
    elif provider == "gemini":
        api_key = api_key_override or settings.GEMINI_API_KEY
        if not api_key:
            raise ValueError("Gemini API key not configured")
        return ChatGoogleGenerativeAI(model=settings.GEMINI_MODEL, api_key=api_key)
    else:
        raise ValueError(f"Unsupported LLM provider: {provider}")

__all__ = ["settings", "get_llm"]