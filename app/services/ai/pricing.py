"""Two separate prices for an AI job.

Credits are what a workspace pays. They depend only on the job, never on the provider or model,
so switching or falling back between AI services doesn't change what people see.

Cost is what the AI service charges us. It is recorded in `ai_usage` for the operator, to check
that credits are priced above it. It never appears in the app. See the report with:

    python -m app.services.ai.pricing --naira 1400
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

TASK_CREDITS = {"meeting_minutes": 10, "report_narrative": 10}

# USD per million tokens (input, output), checked 2026-12-30. The longest matching prefix wins, so
# dated versions of a model are covered too. Providers change these: add or correct a price
# without a deploy with AI_MODEL_PRICES, e.g. {"some-model": [0.5, 2]}.
MODEL_PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-5-6": (4, 20),
    "claude-opus-5-5": (4, 20),
    "claude-sonnet-5-6": (2, 10),
    "claude-sonnet-5-5": (2, 10),
    "claude-haiku-5-5": (0.10, 0.50),
    "gpt-6.3-astra": (8, 40),
    "gpt-6.2-sol": (2, 10),
    "gpt-6.1-terra": (1, 5),
    "gpt-6-luna": (0.10, 0.50),
    "gemini-4-carbon": (4, 20),
    "gemini-4-neon": (3, 15),
    "gemini-4-hydrogen": (1.50, 7.50),
    "gemini-helium": (1.50, 7.50),
    "gemini-3.8-flash": (1.50, 7.50),  # from 1 January 2027
}


def credits_for(task: str) -> int:
    return TASK_CREDITS.get(task, 10)


def _extra_prices() -> dict[str, tuple[float, float]]:
    raw = (os.getenv("AI_MODEL_PRICES") or "").strip()
    if not raw:
        return {}
    try:
        return {str(model): (float(price[0]), float(price[1])) for model, price in json.loads(raw).items()}
    except (ValueError, TypeError, IndexError, KeyError, AttributeError):
        logger.warning('AI_MODEL_PRICES is not valid; expected {"model": [input, output]}. Ignoring it.')
        return {}


def cost_usd(model: str | None, input_tokens: int | None, output_tokens: int | None) -> float | None:
    """What this call cost us, or None when the model's price or its token counts aren't known."""
    if not model or input_tokens is None or output_tokens is None:
        return None
    prices = {**MODEL_PRICES, **_extra_prices()}
    name = model.removeprefix("models/")
    matches = [known for known in prices if name.startswith(known)]
    if not matches:
        return None
    price_in, price_out = prices[max(matches, key=len)]
    return round((input_tokens * price_in + output_tokens * price_out) / 1_000_000, 6)


def cost_report(rows: list[Any], naira_per_usd: float) -> list[str]:
    """One line per job and model: how many, the average cost, and the break-even credit price."""
    groups: dict[tuple[str, str], list[float | None]] = {}
    for row in rows:
        if row.get("ok"):
            # Priced now rather than from the stored figure, so older rows are covered too.
            cost = cost_usd(row.get("model"), row.get("input_tokens"), row.get("output_tokens"))
            groups.setdefault((row.get("task") or "?", row.get("model") or "?"), []).append(cost)
    lines = []
    for (task, model), costs in sorted(groups.items()):
        known = [cost for cost in costs if cost is not None]
        if not known:
            lines.append(f"{task:18} {model:24} {len(costs):4} jobs  price not known: add it to AI_MODEL_PRICES")
            continue
        naira = sum(known) / len(known) * naira_per_usd
        lines.append(
            f"{task:18} {model:24} {len(costs):4} jobs  average ₦{naira:,.0f} each"
            f"  break-even ₦{naira / credits_for(task):,.1f} per credit"
        )
    return lines


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="What AI jobs cost, by model.")
    parser.add_argument("--naira", type=float, required=True, help="naira per US dollar")
    options = parser.parse_args()

    from ...database import store

    print("\n".join(cost_report(store.find_many("ai_usage", {"ok": True}), options.naira)) or "No AI jobs recorded yet.")
