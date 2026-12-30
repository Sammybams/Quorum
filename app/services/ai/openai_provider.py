"""OpenAI, and any service with an OpenAI-compatible Chat Completions API (xAI Grok, or a custom one).

One adapter, configured three ways:
- openai:      OPENAI_API_KEY, optional OPENAI_BASE_URL
- xai:         XAI_API_KEY, base URL XAI_BASE_URL (default https://api.x.ai/v1)
- gemini:      GEMINI_API_KEY, base URL GEMINI_BASE_URL (default: Google's OpenAI-compatible endpoint)
- compatible:  AI_COMPATIBLE_API_KEY + AI_COMPATIBLE_BASE_URL (Groq, DeepSeek, OpenRouter, a local server…)

These providers have no default model: set it in AI_MODEL / AI_FALLBACKS (see registry.py).
"""

from __future__ import annotations

import os
from functools import lru_cache

import openai

from .base import AIError, AIRequest, AIResult, auth_error, billing_error, busy_error, model_error, parse_json_answer

_BILLING_HINTS = ("insufficient_quota", "quota", "credit", "billing", "spending limit", "payment")


@lru_cache(maxsize=8)
def _client(api_key: str, base_url: str | None) -> openai.OpenAI:
    kwargs: dict = {"api_key": api_key, "max_retries": 1, "timeout": 120.0}
    if base_url:
        kwargs["base_url"] = base_url
    return openai.OpenAI(**kwargs)


def _output_tokens(usage) -> int | None:
    """Everything billed as output. Some services leave thinking out of completion_tokens but count
    it in total_tokens, so take whichever is larger."""
    completion = getattr(usage, "completion_tokens", None)
    total, prompt = getattr(usage, "total_tokens", None), getattr(usage, "prompt_tokens", None)
    if completion is None or total is None or prompt is None:
        return completion
    return max(completion, total - prompt)


class OpenAICompatibleProvider:
    def __init__(self, name: str, label: str, key_env: str, base_url_env: str, default_base_url: str | None = None):
        self.name = name
        self.label = label
        self.key_env = key_env
        self.base_url_env = base_url_env
        self.default_base_url = default_base_url

    def base_url(self) -> str | None:
        return (os.getenv(self.base_url_env) or self.default_base_url or "").strip() or None

    def configured(self) -> bool:
        if not os.getenv(self.key_env):
            return False
        # A generic compatible service is only usable once we know where it lives.
        return self.default_base_url is not None or self.name == "openai" or bool(self.base_url())

    def default_model(self) -> str | None:
        return None

    def generate(self, request: AIRequest, model: str) -> AIResult:
        api_key = os.getenv(self.key_env)
        if not api_key:
            raise AIError(f"{self.label} isn't set up on this server ({self.key_env} is missing).", "not_configured", self.name)

        messages = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        messages.append({"role": "user", "content": request.prompt})

        # OpenAI's own limit on a reply's length, and so on its cost. Other services name it differently.
        limits = {"max_completion_tokens": request.max_tokens} if self.name == "openai" else {}
        try:
            response = _client(api_key, self.base_url()).chat.completions.create(
                model=model,
                messages=messages,
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": request.schema_name, "schema": request.schema, "strict": True},
                },
                **limits,
            )
        except openai.APIStatusError as exc:
            raise self._status_error(exc, model) from exc
        except openai.APITimeoutError as exc:
            raise AIError(f"{self.label} took too long to reply. Try again.", "timeout", self.name) from exc
        except openai.APIConnectionError as exc:
            raise AIError(f"Couldn't reach {self.label}. Check the server's connection and try again.", "network", self.name) from exc

        if not response.choices:
            raise AIError("The AI returned an empty reply. Try again.", "bad_response", self.name)
        choice = response.choices[0]
        if choice.finish_reason == "length":
            raise AIError("The AI reply was cut off before it finished. Try again.", "truncated", self.name)
        if choice.finish_reason == "content_filter" or getattr(choice.message, "refusal", None):
            raise AIError("The AI declined to write this one. Try again, or write it by hand.", "refusal", self.name)
        text = (choice.message.content or "").strip()
        if not text:
            raise AIError("The AI returned an empty reply. Try again.", "bad_response", self.name)

        usage = response.usage
        return AIResult(
            data=parse_json_answer(text, self.name),
            provider=self.name,
            model=response.model or model,
            input_tokens=getattr(usage, "prompt_tokens", None) if usage else None,
            output_tokens=_output_tokens(usage),
            raw_text=text,
        )

    def _status_error(self, exc: openai.APIStatusError, model: str) -> AIError:
        body = exc.body if isinstance(exc.body, dict) else {}
        error = body.get("error") if isinstance(body.get("error"), dict) else body
        code = str(error.get("code") or error.get("type") or "")
        message = f"{code} {getattr(exc, 'message', '') or exc}".lower()
        if exc.status_code == 402 or any(hint in message for hint in _BILLING_HINTS):
            return billing_error(self.label, self.name)
        if isinstance(exc, openai.AuthenticationError):
            return auth_error(self.label, self.key_env, self.name)
        if isinstance(exc, openai.PermissionDeniedError):
            return AIError(f"The {self.label} API key isn't allowed to do this. Check its permissions.", "forbidden", self.name)
        if isinstance(exc, openai.NotFoundError) or ("model" in message and ("not found" in message or "does not exist" in message)):
            return model_error(self.label, model, self.name)
        if isinstance(exc, openai.RateLimitError):
            return AIError(f"Too many AI requests to {self.label} right now. Wait a minute and try again.", "rate_limited", self.name)
        if exc.status_code == 413:
            return AIError("This is too long for the AI to read in one go. Shorten it and try again.", "too_large", self.name)
        if isinstance(exc, openai.InternalServerError) or exc.status_code >= 500:
            return busy_error(self.label, self.name)
        detail = str(getattr(exc, "message", "") or "")[:160]
        return AIError(f"{self.label} rejected the request{': ' + detail if detail else '.'}", "rejected", self.name)


def openai_provider() -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider("openai", "OpenAI", "OPENAI_API_KEY", "OPENAI_BASE_URL")


def xai_provider() -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider("xai", "xAI", "XAI_API_KEY", "XAI_BASE_URL", default_base_url="https://api.x.ai/v1")


def gemini_provider() -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        "gemini",
        "Google Gemini",
        "GEMINI_API_KEY",
        "GEMINI_BASE_URL",
        default_base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
    )


def compatible_provider() -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider("compatible", "Custom AI service", "AI_COMPATIBLE_API_KEY", "AI_COMPATIBLE_BASE_URL")
