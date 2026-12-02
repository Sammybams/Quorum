"""One place that talks to the Claude Messages API.

Meeting minutes and audit reports both go through `ask_claude`. It sends a request
shape that fits the configured model, and turns every failure into a `ClaudeError`
whose message is safe to show to workspace admins (no raw API JSON).
"""

from __future__ import annotations

import json
import os
import socket
import time
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import load_dotenv


load_dotenv()

API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"

# Models that take `output_config.effort` (and reject `temperature`).
_EFFORT_MODELS = (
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
# Models where the API can rerun a declined request on another model by itself.
_SERVER_FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}


class ClaudeError(RuntimeError):
    """A failed Claude call. `str(error)` is a plain-language message for the UI."""

    def __init__(self, message: str, kind: str = "error"):
        super().__init__(message)
        self.kind = kind


@dataclass
class ClaudeReply:
    text: str
    model: str


def claude_configured() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))


def claude_model(env_name: str = "ANTHROPIC_MODEL") -> str:
    return (os.getenv(env_name) or os.getenv("ANTHROPIC_MODEL") or DEFAULT_MODEL).strip()


def ask_claude(
    *,
    prompt: str,
    model: str,
    system: str | None = None,
    max_tokens: int = 16000,
    effort: str = "medium",
    timeout: float = 120,
) -> ClaudeReply:
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise ClaudeError("AI isn't set up on this server (ANTHROPIC_API_KEY is missing).", "not_configured")

    payload: dict = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        payload["system"] = system
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    if model.startswith(_EFFORT_MODELS):
        payload["output_config"] = {"effort": effort}
    if model in _SERVER_FALLBACK_MODELS:
        # If the model declines on safety grounds, the API retries on a suitable model itself.
        payload["fallbacks"] = "default"
        headers["anthropic-beta"] = FALLBACK_BETA

    body = json.dumps(payload).encode("utf-8")
    data = _post_with_one_retry(body, headers, timeout, model)

    stop_reason = data.get("stop_reason")
    if stop_reason == "refusal":
        raise ClaudeError("The AI declined to write this one. Try again, or write it by hand.", "refusal")
    if stop_reason == "max_tokens":
        raise ClaudeError("The AI reply was cut off before it finished. Try again.", "truncated")

    text = "\n".join(
        block.get("text", "") for block in data.get("content", []) if block.get("type") == "text" and block.get("text")
    ).strip()
    if not text:
        raise ClaudeError("The AI returned an empty reply. Try again.", "empty")
    return ClaudeReply(text=text, model=data.get("model") or model)


def _post_with_one_retry(body: bytes, headers: dict, timeout: float, model: str) -> dict:
    for attempt in range(2):
        request = Request(API_URL, data=body, headers=headers, method="POST")
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            error = _error_from_http(exc.code, exc.read().decode("utf-8", errors="replace"), model)
            # Overloaded or a server hiccup: worth one more try.
            if error.kind == "unavailable" and attempt == 0:
                time.sleep(2)
                continue
            raise error from exc
        except (TimeoutError, socket.timeout) as exc:
            raise ClaudeError("The AI took too long to reply. Try again.", "timeout") from exc
        except URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise ClaudeError("The AI took too long to reply. Try again.", "timeout") from exc
            raise ClaudeError("Couldn't reach the AI service. Check the server's connection and try again.", "network") from exc
        except json.JSONDecodeError as exc:
            raise ClaudeError("The AI service sent back something unreadable. Try again.", "bad_response") from exc
    raise ClaudeError("Anthropic is busy right now. Try again in a few minutes.", "unavailable")


def _error_from_http(status: int, raw: str, model: str) -> ClaudeError:
    try:
        message = json.loads(raw).get("error", {}).get("message", "") or ""
    except (json.JSONDecodeError, AttributeError):
        message = ""
    lowered = message.lower()

    if "credit balance" in lowered or "billing" in lowered:
        return ClaudeError(
            "The Anthropic account behind this server is out of credits. Add credits in the Anthropic Console, then try again.",
            "billing",
        )
    if status == 401:
        return ClaudeError("The Anthropic API key was rejected. Check ANTHROPIC_API_KEY on the server.", "auth")
    if status == 403:
        return ClaudeError("The Anthropic API key isn't allowed to do this. Check the key's workspace and permissions.", "forbidden")
    if status == 404 or (status == 400 and "model" in lowered and "not" in lowered):
        return ClaudeError(f"The AI model “{model}” isn't available. Check ANTHROPIC_MODEL on the server.", "model")
    if status == 429:
        return ClaudeError("Too many AI requests right now. Wait a minute and try again.", "rate_limited")
    if status == 529 or status >= 500:
        return ClaudeError("Anthropic is busy right now. Try again in a few minutes.", "unavailable")
    if status == 413:
        return ClaudeError("This is too long for the AI to read in one go. Shorten the transcript and try again.", "too_large")
    detail = f": {message[:160]}" if message else "."
    return ClaudeError(f"The AI service rejected the request{detail}", "rejected")
