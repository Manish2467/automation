"""One small client for every OpenAI-compatible chat API.

Groq and Google Gemini (both have free tiers) accept the same request format
as OpenAI's Chat Completions, so we reuse the `openai` package with a
different base_url. No extra dependency needed.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Callable, TypeVar

from pydantic import BaseModel, ValidationError

from config import settings

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class ChatProviderInfo:
    name: str  # shown to the user
    key_env: str
    base_url: str
    model_fn: Callable[[], str]


GROQ = ChatProviderInfo("Groq", "GROQ_API_KEY", "https://api.groq.com/openai/v1", settings.groq_model)
GEMINI = ChatProviderInfo(
    "Gemini", "GEMINI_API_KEY",
    "https://generativelanguage.googleapis.com/v1beta/openai/", settings.gemini_model,
)


def extract_json(text: str) -> str:
    """Pull the JSON object out of a reply that may have ``` fences or extra words."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fenced:
        return fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("The AI reply contained no JSON object.")
    return text[start : end + 1]


class ChatLLM:
    def __init__(self, info: ChatProviderInfo, client: Any | None = None, model: str | None = None):
        self.info = info
        self.provider_name = info.name
        self.key_env = info.key_env
        self.model = model or info.model_fn()
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            api_key = settings.require_key(self.info.key_env)
            from openai import OpenAI

            # Free tiers have per-minute limits; the SDK waits and retries on 429.
            self._client = OpenAI(api_key=api_key, base_url=self.info.base_url,
                                  timeout=180, max_retries=4)
        return self._client

    def complete(self, system: str, user: str) -> str:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=0.2,
        )
        text = response.choices[0].message.content or ""
        if not text.strip():
            raise RuntimeError(f"{self.info.name} returned an empty reply.")
        return text

    def complete_json(self, system: str, user: str, schema: type[T]) -> T:
        """Ask for JSON matching a pydantic model; validate it; retry once if it's wrong."""
        schema_json = json.dumps(schema.model_json_schema(), separators=(",", ":"))
        system_full = (
            f"{system}\n\nReply with ONLY one JSON object that matches this JSON Schema. "
            f"No other text.\nJSON Schema: {schema_json}"
        )
        reply = self.complete(system_full, user)
        try:
            return schema.model_validate_json(extract_json(reply))
        except (ValueError, ValidationError) as first_error:
            retry_user = (
                f"{user}\n\nYour previous reply was not valid: {str(first_error)[:500]}\n"
                "Reply again with ONLY the corrected JSON object."
            )
            reply = self.complete(system_full, retry_user)
            try:
                return schema.model_validate_json(extract_json(reply))
            except (ValueError, ValidationError) as exc:
                raise RuntimeError(
                    f"{self.info.name} did not return valid JSON after a retry: {str(exc)[:300]}"
                ) from exc
