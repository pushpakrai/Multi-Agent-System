from functools import lru_cache
from pathlib import Path
from nemoguardrails import LLMRails, RailsConfig

@lru_cache(maxsize=1)
def rails():
    return LLMRails(RailsConfig.from_path(str(Path(__file__).resolve().parents[2] / 'guardrails')))


async def allowed(messages):
    result = await rails().check_async(messages=messages)
    return getattr(result.status, 'value', result.status).lower() == 'passed'