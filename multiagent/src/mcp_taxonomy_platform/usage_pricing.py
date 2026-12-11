from __future__ import annotations


def estimate_usage_cost(usage, settings) -> float:
    """Estimate one API call's cost using model-specific per-million-token rates."""
    if not settings:
        return 0.0
    discount = 0.5 if getattr(usage, "batch_discount", False) else 1.0
    if usage.model == settings.embedding_model:
        return discount * usage.prompt_tokens * settings.embedding_input_price_per_million / 1_000_000
    uncached = max(0, usage.prompt_tokens - usage.cached_prompt_tokens)
    return discount * (
        uncached * settings.input_price_per_million
        + usage.cached_prompt_tokens * settings.cached_input_price_per_million
        + usage.completion_tokens * settings.output_price_per_million
    ) / 1_000_000
