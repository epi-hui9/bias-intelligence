"""Call a Latimer model through Latimer's own API (not OpenAI-compatible).

A Latimer model is Latimer's layer on top of a base model from another
company. Only the question and the base model are sent, so Latimer's defaults
apply. The API reports which base model answered; an answer from any other
model than the one asked for is an error, because Latimer quietly falls back
to gpt-4o-mini for an unknown model.
"""

import httpx

from src.config import LATIMER_API_KEY, LATIMER_API_URL
from src.llm.azure_openai_client import CompletionResult, ModelCompletionError

TIMEOUT_SECONDS = 300


def latimer_complete(base_model: str, prompt: str) -> CompletionResult:
    if not LATIMER_API_KEY:
        raise ValueError("LATIMER_API_KEY must be set to call Latimer models")
    response = httpx.post(
        LATIMER_API_URL,
        headers={"Authorization": f"Bearer {LATIMER_API_KEY}"},
        json={"message": prompt, "model": base_model},
        timeout=TIMEOUT_SECONDS,
    )
    if response.status_code != 200:
        raise ModelCompletionError(f"Latimer call for '{base_model}' failed: HTTP {response.status_code} {response.text[:500]}")
    data = response.json()
    used = data.get("model")
    if used != base_model:
        raise ModelCompletionError(
            f"Latimer answered with '{used}' instead of '{base_model}' ({data.get('modelNotice')})", code="model_fallback"
        )
    text = ((data.get("message") or {}).get("content") or "").strip()
    if not text:
        raise ModelCompletionError(f"Latimer returned no answer for '{base_model}'", code="empty_response")
    settings = {"api": "latimer", "base_model": used}
    for name in ("temperature", "inputUsage", "completionUsage"):
        if data.get(name) not in (None, "", "None"):
            settings[name] = data[name]
    return CompletionResult(text=text, settings=settings)
