# Modified for TripDesk AI: authentication, persistence, testing and workflow updates (2026).
from functools import lru_cache
import os
from app.settings import model_provider


@lru_cache(maxsize=1)
def get_llm():
    if model_provider() == "gemini":
        from app.services.gemini import GeminiModel
        return GeminiModel()
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0, timeout=25, max_retries=0, max_tokens=800)
