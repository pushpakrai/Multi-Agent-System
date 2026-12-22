"""Lightweight OpenAI safety checks for resource-constrained hosting."""
import os
import re
from functools import lru_cache

from openai import AsyncOpenAI


@lru_cache(maxsize=1)
def client():
    return AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=12, max_retries=0)


async def allowed(messages):
    text = "\n".join(m.get("content", "") for m in messages)
    # Block long payment-style numbers even when separated by spaces/hyphens.
    if re.search(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)", text):
        return False
    result = await client().moderations.create(model="omni-moderation-latest", input=text)
    # Fail closed when the provider does not supply a decision.
    if not result.results:
        raise RuntimeError("No moderation decision")
    return not any(item.flagged for item in result.results)
