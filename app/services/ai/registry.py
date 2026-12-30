"""Which provider and model each AI task uses, and the fallback chain between them.

Environment settings (all optional except one provider's API key):

  AI_PROVIDER          anthropic | openai | xai | gemini | compatible
                       (default: the first one with an API key, in that order)
  AI_MODEL             model for AI_PROVIDER (Anthropic defaults to claude-opus-5-5;
                       the others need one). ANTHROPIC_MODEL still works for Anthropic.
  AI_<TASK>_MODEL      per-task override, as "model" or "provider:model",
                       e.g. AI_REPORT_MODEL=openai:<model>. ANTHROPIC_REPORT_MODEL still works.
  AI_FALLBACKS         comma-separated "provider:model" entries tried in order when the
                       main one fails, e.g. "openai:<model>,xai:<model>".

Each provider reads its own key: ANTHROPIC_API_KEY, OPENAI_API_KEY, XAI_API_KEY,
GEMINI_API_KEY, AI_COMPATIBLE_API_KEY (+ AI_COMPATIBLE_BASE_URL).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from .anthropic_provider import AnthropicProvider
from .base import AIError, AIProvider, AIRequest, AIResult
from .openai_provider import compatible_provider, gemini_provider, openai_provider, xai_provider

logger = logging.getLogger(__name__)

PROVIDERS: dict[str, AIProvider] = {
    provider.name: provider
    for provider in (AnthropicProvider(), openai_provider(), xai_provider(), gemini_provider(), compatible_provider())
}
_PROVIDER_ALIASES = {"claude": "anthropic", "grok": "xai", "x.ai": "xai", "google": "gemini", "openai-compatible": "compatible"}
_TASK_ENV = {"meeting_minutes": "AI_MINUTES_MODEL", "report_narrative": "AI_REPORT_MODEL"}
_LEGACY_TASK_ENV = {"report_narrative": "ANTHROPIC_REPORT_MODEL"}

UsageLogger = Callable[[dict[str, Any]], None]


@dataclass(frozen=True)
class Route:
    provider: str
    model: str | None

    @property
    def label(self) -> str:
        return f"{self.provider}:{self.model}" if self.model else self.provider


def _provider_name(value: str) -> str:
    key = value.strip().lower()
    return _PROVIDER_ALIASES.get(key, key)


def _parse_route(value: str, default_provider: str) -> Route:
    value = value.strip()
    if ":" in value:
        provider, model = value.split(":", 1)
        name = _provider_name(provider)
        if name in PROVIDERS:
            return Route(name, model.strip() or None)
    return Route(default_provider, value or None)


def primary_provider() -> str:
    configured = (os.getenv("AI_PROVIDER") or "").strip()
    if configured:
        return _provider_name(configured)
    for name, provider in PROVIDERS.items():
        if provider.configured():
            return name
    return "anthropic"


def _primary_model(provider: str) -> str | None:
    model = (os.getenv("AI_MODEL") or "").strip()
    if not model and provider == "anthropic":
        model = (os.getenv("ANTHROPIC_MODEL") or "").strip()
    return model or None


def routes_for(task: str) -> list[Route]:
    """The main route for a task, then the fallbacks, without duplicates."""
    provider = primary_provider()
    override = os.getenv(_TASK_ENV.get(task, "")) or ""
    legacy = os.getenv(_LEGACY_TASK_ENV.get(task, "")) or ""
    if override.strip():
        main = _parse_route(override, provider)
    elif legacy.strip() and provider == "anthropic":
        main = Route("anthropic", legacy.strip())
    else:
        main = Route(provider, _primary_model(provider))

    routes = [main]
    for entry in (os.getenv("AI_FALLBACKS") or "").split(","):
        if entry.strip():
            route = _parse_route(entry, provider)
            if route not in routes:
                routes.append(route)
    return routes


def _usable(route: Route) -> tuple[AIProvider, str] | None:
    provider = PROVIDERS.get(route.provider)
    if not provider or not provider.configured():
        return None
    model = route.model or provider.default_model()
    return (provider, model) if model else None


def ai_configured(task: str = "meeting_minutes") -> bool:
    return any(_usable(route) for route in routes_for(task))


def run(request: AIRequest, *, log_usage: UsageLogger | None = None) -> AIResult:
    """Try each configured route in order; return the first success.

    If every route fails, raise the main route's error (that is the one admins need to fix),
    noting that the backups failed too.
    """
    attempts: list[dict[str, Any]] = []
    errors: list[AIError] = []
    for route in routes_for(request.task):
        usable = _usable(route)
        if not usable:
            continue
        provider, model = usable
        started = datetime.utcnow()
        try:
            result = provider.generate(request, model)
        except AIError as exc:
            exc.provider = exc.provider or provider.name
            errors.append(exc)
            level = logging.ERROR if exc.kind in {"auth", "billing", "forbidden", "model", "not_configured"} else logging.WARNING
            logger.log(level, "AI %s failed on %s:%s (%s): %s", request.task, provider.name, model, exc.kind, exc)
            attempt = {"provider": provider.name, "model": model, "ok": False, "error_kind": exc.kind}
        else:
            attempt = {
                "provider": result.provider,
                "model": result.model,
                "ok": True,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
            }
        attempt.update(task=request.task, started_at=started, duration_ms=int((datetime.utcnow() - started).total_seconds() * 1000))
        attempts.append(attempt)
        if log_usage:
            try:
                log_usage(dict(attempt))
            except Exception:  # usage logging must never break the feature
                logger.exception("Recording AI usage failed")
        if attempt["ok"]:
            result.attempts = attempts
            return result

    if not errors:
        raise AIError(
            "AI isn't set up on this server. Add an API key for Anthropic, OpenAI, xAI or Gemini (see AI settings).",
            "not_configured",
        )
    first = errors[0]
    if len(errors) > 1:
        raise AIError(f"{first} The backup AI providers failed too.", first.kind, first.provider)
    raise first


def _problem(provider: AIProvider | None, model: str | None) -> str | None:
    if not provider:
        return "Unknown provider"
    if not os.getenv(provider.key_env):
        return f"Missing {provider.key_env}"
    if not provider.configured():
        return f"Missing {getattr(provider, 'base_url_env', 'base URL')}"
    if not model:
        return "No model set"
    return None


def describe() -> dict[str, Any]:
    """What the server is set up to use, for the settings page. Never includes keys."""
    tasks = {}
    for task in _TASK_ENV:
        chain = []
        for index, route in enumerate(routes_for(task)):
            provider = PROVIDERS.get(route.provider)
            model = route.model or (provider.default_model() if provider else None)
            chain.append(
                {
                    "role": "main" if index == 0 else "backup",
                    "provider": route.provider,
                    "provider_label": provider.label if provider else route.provider,
                    "model": model,
                    "ready": bool(provider and provider.configured() and model),
                    "problem": _problem(provider, model),
                }
            )
        tasks[task] = chain
    return {
        "configured": any(step["ready"] for chain in tasks.values() for step in chain),
        "tasks": tasks,
    }
