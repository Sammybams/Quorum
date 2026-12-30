"""Provider-neutral types for Quorum's AI features.

Features describe *what* they need (an `AIRequest` with a JSON schema for the answer);
a provider adapter decides *how* to ask its API for it. Every adapter returns an
`AIResult` and raises `AIError`, so callers never see an SDK-specific type.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Protocol


class AIError(RuntimeError):
    """A failed AI call. `str(error)` names the provider and what to fix, for the server logs.
    `public_message` is what people in a workspace see: nothing about who runs the AI.

    `kind` is one of: not_configured, billing, auth, forbidden, model, rate_limited,
    unavailable, timeout, network, too_large, truncated, refusal, bad_response, rejected.
    """

    def __init__(self, message: str, kind: str = "rejected", provider: str | None = None):
        super().__init__(message)
        self.kind = kind
        self.provider = provider

    @property
    def public_message(self) -> str:
        if self.kind in {"rate_limited", "unavailable", "timeout", "network"}:
            return "The AI is busy right now. Try again in a few minutes."
        if self.kind == "too_large":
            return "This is too long for the AI to read in one go. Shorten it and try again."
        if self.kind == "refusal":
            return "The AI declined to write this one. Try again, or write it by hand."
        if self.kind in {"truncated", "bad_response"}:
            return "The AI reply didn't come through properly. Try again."
        return "AI drafting isn't available right now. Try again later."


@dataclass
class AIRequest:
    task: str  # e.g. "meeting_minutes", "report_narrative"; used for usage logs
    prompt: str
    schema_name: str
    schema: dict[str, Any]  # JSON Schema for the answer (strict: every property required)
    system: str | None = None
    max_tokens: int = 16000
    effort: str = "medium"  # only sent to models that understand it


@dataclass
class AIResult:
    data: dict[str, Any]
    provider: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    raw_text: str = ""
    attempts: list[dict[str, Any]] = field(default_factory=list)


class AIProvider(Protocol):
    name: str
    label: str
    key_env: str

    def configured(self) -> bool: ...

    def default_model(self) -> str | None: ...

    def generate(self, request: AIRequest, model: str) -> AIResult: ...


# Messages shared by every adapter, so the wording is the same whichever provider fails.
def billing_error(provider_label: str, provider: str) -> AIError:
    return AIError(
        f"The {provider_label} account behind this server is out of credits or over its spending limit. "
        f"Add credits with {provider_label}, then try again.",
        "billing",
        provider,
    )


def auth_error(provider_label: str, env_name: str, provider: str) -> AIError:
    return AIError(f"The {provider_label} API key was rejected. Check {env_name} on the server.", "auth", provider)


def model_error(provider_label: str, model: str, provider: str) -> AIError:
    return AIError(f"{provider_label} doesn't offer the model “{model}” to this key. Check the AI model setting.", "model", provider)


def busy_error(provider_label: str, provider: str) -> AIError:
    return AIError(f"{provider_label} is busy right now. Try again in a few minutes.", "unavailable", provider)


def parse_json_answer(text: str, provider: str) -> dict[str, Any]:
    """Structured output should already be pure JSON; this also copes with stray prose or fences."""
    cleaned = text.strip()
    candidates = [cleaned]
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fenced:
        candidates.append(fenced.group(1))
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start >= 0 and end > start:
        candidates.append(cleaned[start : end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    raise AIError("The AI reply wasn't in the expected format. Try again.", "bad_response", provider)
