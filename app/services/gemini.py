"""Gemini Developer API adapter. Secrets stay in server-side request headers."""
import os
import re
from types import SimpleNamespace

import requests


DEFAULT_MODEL = "gemini-3.5-flash-lite"


class GeminiError(RuntimeError):
    def __init__(self, status_code, message="Gemini request failed"):
        super().__init__(message)
        self.status_code = status_code


class GeminiBlocked(GeminiError):
    def __init__(self):
        super().__init__(422, "Gemini safety response blocked")


class GeminiModel:
    def __init__(self, *, model=None, api_key=None, post=None):
        self.model = model or os.getenv("GEMINI_MODEL", DEFAULT_MODEL)
        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self.post = post or requests.post
        if not re.fullmatch(r"gemini-[a-z0-9.-]+", self.model):
            raise ValueError("Invalid GEMINI_MODEL")
        if not self.api_key.strip():
            raise GeminiError(401, "Gemini key missing")

    def invoke(self, messages, schema=None):
        system = "\n".join(text for role, text in messages if role == "system")
        contents = [{"role": "model" if role == "assistant" else "user",
                     "parts": [{"text": text}]} for role, text in messages if role != "system"]
        config = {"temperature": 0.1, "maxOutputTokens": 1000}
        if schema is not None:
            config.update(responseMimeType="application/json", responseJsonSchema=schema.model_json_schema())
        payload = {"contents": contents, "generationConfig": config,
                   "safetySettings": [{"category": category, "threshold": "BLOCK_MEDIUM_AND_ABOVE"}
                                      for category in ("HARM_CATEGORY_HARASSMENT", "HARM_CATEGORY_HATE_SPEECH",
                                                       "HARM_CATEGORY_SEXUALLY_EXPLICIT", "HARM_CATEGORY_DANGEROUS_CONTENT")]}
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        try:
            response = self.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                json=payload, timeout=(5, 35), allow_redirects=False)
            if not response.ok:
                raise GeminiError(response.status_code)
            data = response.json()
            if data.get("promptFeedback", {}).get("blockReason"):
                raise GeminiBlocked()
            candidates = data.get("candidates", [])
            if not candidates:
                raise GeminiError(502, "Gemini returned no answer")
            candidate = candidates[0]
            if candidate.get("finishReason") in {"SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION"}:
                raise GeminiBlocked()
            if candidate.get("finishReason") != "STOP":
                raise GeminiError(502, "Gemini response incomplete")
            text = "".join(p.get("text", "") for p in candidate.get("content", {}).get("parts", [])
                           if isinstance(p.get("text"), str) and not p.get("thought"))
            if not text.strip():
                raise GeminiError(502, "Gemini returned empty text")
            if schema is not None:
                return schema.model_validate_json(text)
            usage = data.get("usageMetadata", {})
            return SimpleNamespace(text=text, usage_metadata={
                "input_tokens": usage.get("promptTokenCount", 0),
                "output_tokens": usage.get("candidatesTokenCount", 0),
                "total_tokens": usage.get("totalTokenCount", 0)})
        except GeminiError:
            raise
        except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError):
            # Never reflect provider errors, credentials, or user input.
            raise GeminiError(502, "Gemini unavailable or invalid response") from None

    def with_structured_output(self, schema):
        return SimpleNamespace(invoke=lambda messages: self.invoke(messages, schema))
