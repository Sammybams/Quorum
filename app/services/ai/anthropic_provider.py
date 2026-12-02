"""Claude, through the official `anthropic` SDK."""

from __future__ import annotations

import os
from functools import lru_cache

import anthropic

from .base import AIError, AIRequest, AIResult, auth_error, billing_error, busy_error, model_error, parse_json_answer

NAME = "anthropic"
LABEL = "Anthropic"
DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"

# Current models: take `output_config` (effort + JSON-schema output) and reject sampling params.
_CURRENT_MODELS = (
    "claude-fable-5",
    "claude-mythos-5",
    "claude-opus-5",
    "claude-sonnet-5",
    "claude-haiku-5",
    "claude-opus-4-6",
    "claude-opus-4-7",
    "claude-opus-4-8",
    "claude-sonnet-4-6",
)
# Models where the API reruns a declined request on another suitable model by itself.
_SERVER_FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}


@lru_cache(maxsize=4)
def _client(api_key: str) -> anthropic.Anthropic:
    # One retry: the SDK backs off on 429/5xx; the registry handles switching providers.
    return anthropic.Anthropic(api_key=api_key, max_retries=1, timeout=120.0)


class AnthropicProvider:
    name = NAME
    label = LABEL
    key_env = "ANTHROPIC_API_KEY"

    def configured(self) -> bool:
        return bool(os.getenv(self.key_env))

    def default_model(self) -> str | None:
        return DEFAULT_MODEL

    def generate(self, request: AIRequest, model: str) -> AIResult:
        api_key = os.getenv(self.key_env)
        if not api_key:
            raise AIError("Anthropic isn't set up on this server (ANTHROPIC_API_KEY is missing).", "not_configured", NAME)

        current = model.startswith(_CURRENT_MODELS)
        params: dict = {
            "model": model,
            "max_tokens": request.max_tokens,
            "messages": [{"role": "user", "content": request.prompt}],
        }
        if request.system:
            params["system"] = request.system
        if current:
            params["output_config"] = {
                "effort": request.effort,
                "format": {"type": "json_schema", "schema": request.schema},
            }

        client = _client(api_key)
        try:
            if model in _SERVER_FALLBACK_MODELS:
                response = client.beta.messages.create(**params, betas=[FALLBACK_BETA], fallbacks="default")
            else:
                response = client.messages.create(**params)
        except anthropic.APIStatusError as exc:
            raise _status_error(exc, model) from exc
        except anthropic.APITimeoutError as exc:
            raise AIError("Anthropic took too long to reply. Try again.", "timeout", NAME) from exc
        except anthropic.APIConnectionError as exc:
            raise AIError("Couldn't reach Anthropic. Check the server's connection and try again.", "network", NAME) from exc

        if response.stop_reason == "refusal":
            raise AIError("The AI declined to write this one. Try again, or write it by hand.", "refusal", NAME)
        if response.stop_reason == "max_tokens":
            raise AIError("The AI reply was cut off before it finished. Try again.", "truncated", NAME)

        text = "\n".join(block.text for block in response.content if block.type == "text" and block.text).strip()
        if not text:
            raise AIError("The AI returned an empty reply. Try again.", "bad_response", NAME)
        usage = response.usage
        return AIResult(
            data=parse_json_answer(text, NAME),
            provider=NAME,
            model=response.model or model,
            input_tokens=getattr(usage, "input_tokens", None),
            output_tokens=getattr(usage, "output_tokens", None),
            raw_text=text,
        )


def _status_error(exc: anthropic.APIStatusError, model: str) -> AIError:
    message = str(getattr(exc, "message", "") or exc).lower()
    if (
        exc.status_code == 402
        or "credit balance" in message
        or "billing" in message
        or "spend limit" in message
        or "spending limit" in message
    ):
        return billing_error(LABEL, NAME)
    if isinstance(exc, anthropic.AuthenticationError):
        return auth_error(LABEL, "ANTHROPIC_API_KEY", NAME)
    if isinstance(exc, anthropic.PermissionDeniedError):
        return AIError("The Anthropic API key isn't allowed to do this. Check the key's workspace and permissions.", "forbidden", NAME)
    if isinstance(exc, anthropic.NotFoundError) or (exc.status_code == 400 and "model" in message and "not" in message):
        return model_error(LABEL, model, NAME)
    if isinstance(exc, anthropic.RateLimitError):
        return AIError("Too many AI requests to Anthropic right now. Wait a minute and try again.", "rate_limited", NAME)
    if exc.status_code == 413:
        return AIError("This is too long for the AI to read in one go. Shorten it and try again.", "too_large", NAME)
    if isinstance(exc, anthropic.InternalServerError) or exc.status_code >= 500:
        return busy_error(LABEL, NAME)
    detail = str(getattr(exc, "message", "") or "")[:160]
    return AIError(f"Anthropic rejected the request{': ' + detail if detail else '.'}", "rejected", NAME)
