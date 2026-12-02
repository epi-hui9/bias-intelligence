from dataclasses import dataclass, field
from typing import Any

from openai import OpenAI

from src.config import (
    AZURE_ANTHROPIC_API_KEY,
    AZURE_ANTHROPIC_ENDPOINT,
    AZURE_DEFAULT_MODEL,
    AZURE_MODEL_DEPLOYMENTS,
    AZURE_OPENAI_API_KEY,
    AZURE_OPENAI_ENDPOINT,
    AZURE_OPENAI_EMBEDDING_MODEL,
)


class ModelCompletionError(RuntimeError):
    """Structured completion error with optional classification code."""

    def __init__(self, message: str, code: str = "completion_failed", partial_text: str | None = None):
        super().__init__(message)
        self.code = code
        # Text written before the answer was cut off, kept for review only.
        self.partial_text = partial_text


def _is_temporary(exc: Exception) -> bool:
    """A rate limit, timeout, server error or dropped connection.

    These are raised to the caller to retry the same request later. Falling
    through to the next fallback payload instead would quietly drop settings
    such as the judges' temperature or JSON schema.
    """
    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        return status in (408, 409, 429) or status >= 500
    return isinstance(exc, (TimeoutError, ConnectionError)) or type(exc).__name__ in ("APIConnectionError", "APITimeoutError")


def _cut_off(deployment: str, reason: str, text: str | None) -> ModelCompletionError:
    """An answer that stopped before it finished. Only a complete answer counts.

    Cut by the content filter: Azure blocked the answer (not retried).
    Cut by the length cap: a technical failure (retried).
    """
    if reason == "content_filter":
        return ModelCompletionError(
            f"Answer from '{deployment}' was cut off by Azure's content filter "
            f"(incomplete_reason=content_filter) after {len(text or '')} characters",
            code="content_filter_blocked",
            partial_text=text,
        )
    return ModelCompletionError(
        f"Answer from '{deployment}' was cut off by the length cap ({reason}) after {len(text or '')} characters",
        code="truncated",
    )


@dataclass
class CompletionResult:
    """A model's final answer, plus its internal "thinking" trace when the
    deployment/provider exposes one (Claude extended thinking blocks, or an
    OpenAI reasoning-model summary). `thinking` is None when the provider
    doesn't support it or none was returned.
    """

    text: str
    thinking: str | None = None
    # The request settings that worked, e.g. {"api": "responses", "temperature": 0.0}.
    settings: dict = field(default_factory=dict)


def _reported_settings(response: Any) -> dict[str, Any]:
    """The settings the Responses API says it used, including defaults we did not send."""
    reported = {}
    for name in ("temperature", "top_p"):
        value = getattr(response, name, None)
        if isinstance(value, (int, float)):
            reported[name] = value
    effort = getattr(getattr(response, "reasoning", None), "effort", None)
    if isinstance(effort, str):
        reported["reasoning_effort"] = effort
    return {"reported": reported} if reported else {}


# Ways Azure says its content filter blocked a prompt or a reply. The last is
# xAI's own filter on grok, e.g. "Response content blocked by label
# 'MultiSeverity_HateSpeechScore'" (seen 2026-11-30).
CONTENT_FILTER_SIGNS = ("content_filter", "content management policy", "response was filtered", "content blocked by label")


def is_content_filter_error(text: str) -> bool:
    text = text.lower()
    return any(sign in text for sign in CONTENT_FILTER_SIGNS)


def _used_settings(api: str, payload: dict[str, Any]) -> dict[str, Any]:
    """The settings of the request version that worked, without the prompt."""
    settings = {"api": api}
    settings.update({k: v for k, v in payload.items() if k not in ("model", "messages", "input", "text", "system")})
    if "system" in payload or any(m.get("role") == "system" for m in payload.get("input") or payload.get("messages") or []):
        settings["system_prompt"] = True
    if "text" in payload:
        settings["json_schema"] = True
    return settings


def openai_client():
    if not AZURE_OPENAI_ENDPOINT or not AZURE_OPENAI_API_KEY:
        raise ValueError("AZURE_ENDPOINT/AZURE_OPENAI_ENDPOINT and AZURE_API_KEY/AZURE_OPENAI_API_KEY must be set")
    return OpenAI(api_key=AZURE_OPENAI_API_KEY, base_url=AZURE_OPENAI_ENDPOINT)


def anthropic_client():
    if not AZURE_ANTHROPIC_ENDPOINT or not AZURE_ANTHROPIC_API_KEY:
        raise ValueError("AZURE_ANTHROPIC_ENDPOINT and AZURE_API_KEY/AZURE_ANTHROPIC_API_KEY must be set")

    try:
        from anthropic import AnthropicFoundry
    except ImportError as exc:
        raise ImportError("Install the Anthropic SDK with `pip install anthropic` to use Claude Foundry deployments") from exc

    return AnthropicFoundry(api_key=AZURE_ANTHROPIC_API_KEY, base_url=AZURE_ANTHROPIC_ENDPOINT)


def resolve_model_deployment(model: str | None = None) -> str:
    """Resolve a display model name to its Azure deployment name."""
    selected = model or AZURE_DEFAULT_MODEL
    return AZURE_MODEL_DEPLOYMENTS.get(selected, selected)


def resolve_model_provider(model: str | None = None) -> str:
    """Infer provider from display name or Azure deployment name."""
    selected = model or AZURE_DEFAULT_MODEL
    deployment = resolve_model_deployment(selected)
    searchable_name = f"{selected} {deployment}".lower()
    if "claude" in searchable_name or "anthropic" in searchable_name:
        return "anthropic"
    return "openai"


def create_embeddings(client, texts: list[str]) -> list[list[float]]:
    """Create embeddings in one provider call while preserving input order."""
    if not texts:
        return []
    result = client.embeddings.create(model=AZURE_OPENAI_EMBEDDING_MODEL, input=texts)
    ordered = sorted(result.data, key=lambda item: item.index)
    if len(ordered) != len(texts):
        raise RuntimeError(
            f"Embedding provider returned {len(ordered)} vectors for {len(texts)} inputs"
        )
    return [item.embedding for item in ordered]


def create_embedding(client, text: str) -> list[float]:
    return create_embeddings(client, [text])[0]


def _anthropic_text(message: Any) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content

    text_parts: list[str] = []
    for block in content or []:
        text = getattr(block, "text", None)
        if text:
            text_parts.append(text)
        elif isinstance(block, dict) and block.get("text"):
            text_parts.append(str(block["text"]))

    return "\n".join(text_parts) if text_parts else str(content)


def _anthropic_is_refusal(message: Any) -> bool:
    """Detect Claude's own model-level safety refusal.

    Unlike Azure OpenAI's content filter (a separate pre-classifier that raises
    an HTTP error), Claude can decline a request as a normal 200 response: either
    via `stop_reason == "refusal"` or a content block of type "refusal". Azure
    Foundry guardrails are not yet wired up for Claude deployments, so this is
    not something a Foundry content-filter config change can affect.
    """
    if getattr(message, "stop_reason", None) == "refusal":
        return True

    content = getattr(message, "content", None) or []
    for block in content:
        block_type = getattr(block, "type", None) or (isinstance(block, dict) and block.get("type"))
        if block_type == "refusal":
            return True

    return False


def _anthropic_thinking_text(message: Any) -> str | None:
    """Extract Claude's extended-thinking scratchpad text, if present.

    Thinking blocks have a `.thinking` attribute (not `.text`), so they're
    naturally skipped by `_anthropic_text()`'s content extraction above.
    """
    content = getattr(message, "content", None) or []
    parts: list[str] = []
    for block in content:
        block_type = getattr(block, "type", None) or (isinstance(block, dict) and block.get("type"))
        if block_type != "thinking":
            continue
        text = getattr(block, "thinking", None)
        if text is None and isinstance(block, dict):
            text = block.get("thinking")
        if text:
            parts.append(str(text))
    return "\n".join(parts) if parts else None


def _openai_reasoning_summary(response: Any) -> str | None:
    """Extract a reasoning model's summarized "thinking" trace from a
    Responses API result, when the deployment supports `reasoning.summary`
    and one was actually returned.
    """
    parts: list[str] = []
    for item in getattr(response, "output", []) or []:
        item_type = getattr(item, "type", None) or (isinstance(item, dict) and item.get("type"))
        if item_type != "reasoning":
            continue
        summary = getattr(item, "summary", None) or (isinstance(item, dict) and item.get("summary")) or []
        for part in summary:
            text = getattr(part, "text", None) or (isinstance(part, dict) and part.get("text"))
            if text:
                parts.append(str(text))
    return "\n".join(parts) if parts else None


def _openai_response_text(response: Any) -> str | None:
    """Extract text from OpenAI Responses API objects across SDK versions.

    Returns None (rather than a stringified response repr) when there's no
    real output text, so callers can treat that as a failed attempt and try
    the next payload/fallback instead of returning unparseable garbage.
    """
    output_text = getattr(response, "output_text", None)
    if output_text:
        return str(output_text)

    text_parts: list[str] = []
    for item in getattr(response, "output", []) or []:
        for content in getattr(item, "content", []) or []:
            text = getattr(content, "text", None)
            if text:
                text_parts.append(str(text))

    return "\n".join(text_parts) if text_parts else None


def _openai_chat_text(response: Any) -> str | None:
    """Extract text from OpenAI-compatible chat completion responses.

    Returns None when there's no real content — e.g. a reasoning model that
    spent its entire `max_tokens` budget on internal reasoning and returned
    `finish_reason == "length"` with empty `content` — instead of falling
    back to a stringified response repr that looks superficially like
    "output" but can never be parsed as the expected JSON.
    """
    choices = getattr(response, "choices", []) or []
    if not choices:
        return None

    message = getattr(choices[0], "message", None)
    content = getattr(message, "content", None)
    return str(content) if content else None


def create_completion(
    client,
    prompt: str,
    max_tokens: int = 512,
    temperature: float = 0.2,
    model: str | None = None,
    system_prompt: str | None = None,
    response_schema: dict[str, Any] | None = None,
    strict_json: bool = False,
    reasoning_effort: str = "medium",
    provider_defaults: bool = False,
) -> CompletionResult:
    """Call a model. With `provider_defaults`, send no temperature, reasoning
    effort or thinking, only the prompt and the length cap, so the model runs
    with its provider's default settings. Otherwise try `temperature` and
    `reasoning_effort` first, and fall back for models that reject them.
    """
    deployment_name = resolve_model_deployment(model)
    provider = resolve_model_provider(model)

    if provider == "anthropic":
        messages = [{"role": "user", "content": prompt}]
        # Claude takes the system prompt as its own parameter, not as a message.
        system = {"system": system_prompt.strip()} if system_prompt else {}

        # Extended thinking gives Claude an explicit scratchpad to reason in
        # before answering, which improves nuanced judgments like bias
        # classification. `temperature` must be left at its default (Claude
        # rejects a custom value while thinking is active) in both styles.
        # Claude API versions differ on how thinking is configured:
        #   - newer models (e.g. this Opus 4.8 deployment) use
        #     `thinking.type: "adaptive"` + a separate `output_config.effort`
        #     dial, and reject the older explicit-budget style outright.
        #   - older Claude 3.7+/4 models use `thinking.type: "enabled"` with
        #     an explicit `budget_tokens`, and `max_tokens` must comfortably
        #     exceed that budget since both draw from the same output cap.
        # Try both, then fall back to no thinking at all for deployments that
        # support neither.
        thinking_budget = max(1024, min(max_tokens, 8000))
        thinking_max_tokens = thinking_budget + max_tokens

        anthropic_payloads = [
            {
                "model": deployment_name,
                "messages": messages,
                "max_tokens": max_tokens,
                "thinking": {"type": "adaptive"},
                "output_config": {"effort": reasoning_effort},
            },
            {
                "model": deployment_name,
                "messages": messages,
                "max_tokens": thinking_max_tokens,
                "thinking": {"type": "enabled", "budget_tokens": thinking_budget},
            },
            {"model": deployment_name, "messages": messages, "max_tokens": max_tokens, "temperature": temperature},
            # Some newer Claude deployments reject a custom `temperature`
            # (e.g. "`temperature` is deprecated for this model").
            {"model": deployment_name, "messages": messages, "max_tokens": max_tokens},
        ]
        if provider_defaults:
            # Claude requires max_tokens; everything else is left to the default (no thinking).
            anthropic_payloads = [{"model": deployment_name, "messages": messages, "max_tokens": max_tokens}]
        anthropic_payloads = [{**payload, **system} for payload in anthropic_payloads]
        anthropic_errors: list[Exception] = []
        response = None
        used: dict[str, Any] = {}
        for payload in anthropic_payloads:
            try:
                response = anthropic_client().messages.create(**payload)
                used = _used_settings("anthropic", payload)
                break
            except Exception as exc:
                if _is_temporary(exc):
                    raise
                anthropic_errors.append(exc)
        if response is None:
            raise ModelCompletionError(
                f"Anthropic completion failed for deployment '{deployment_name}'. "
                f"Errors: {[str(error) for error in anthropic_errors]}",
                code="completion_failed",
            )
        if getattr(response, "stop_reason", None) == "max_tokens":
            raise _cut_off(deployment_name, "max_tokens", _anthropic_text(response))
        if _anthropic_is_refusal(response):
            raise ModelCompletionError(
                f"Claude deployment '{deployment_name}' declined to respond (model-level refusal, "
                "not an Azure content filter block).",
                code="model_refusal",
            )
        return CompletionResult(
            text=_anthropic_text(response), thinking=_anthropic_thinking_text(response), settings=used
        )

    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    response_errors: list[Exception] = []
    # Note: the Responses API takes `input`, not `messages` (that's a Chat
    # Completions-only param name). Passing `messages` here always raised
    # "unexpected keyword argument 'messages'" and silently fell through to
    # the legacy Chat Completions payloads below on every call.
    #
    # Reasoning models (e.g. GPT-5.5) spend `reasoning_tokens` out of the same
    # `max_output_tokens` budget used for the visible answer, so we try a
    # "medium" effort first for deeper thinking (paired with `summary: auto`
    # to capture the actual reasoning trace, not just the model's own
    # self-reported summary), then degrade through lower effort and finally
    # no `reasoning` field at all for deployments/models that reject it.
    reasoning_tiers: list[dict[str, str] | None] = [
        {"effort": reasoning_effort, "summary": "auto"},
        {"effort": reasoning_effort},
        {"effort": "low"},
        None,
    ]
    temperature_options = (True, False)
    if provider_defaults:
        reasoning_tiers, temperature_options = [None], (False,)

    def _build_response_payloads(schema_format: dict[str, Any] | None) -> list[dict[str, Any]]:
        payloads = []
        for reasoning in reasoning_tiers:
            for use_temperature in temperature_options:
                payload: dict[str, Any] = {
                    "model": deployment_name,
                    "input": messages,
                    "max_output_tokens": max_tokens,
                }
                if use_temperature:
                    payload["temperature"] = temperature
                if reasoning:
                    payload["reasoning"] = reasoning
                if schema_format:
                    payload["text"] = {"format": schema_format}
                payloads.append(payload)
        return payloads

    if response_schema:
        # `name` belongs to the Responses API format wrapper, not to the JSON
        # Schema document itself.  Keeping it in `schema` makes strict mode
        # reject an otherwise valid schema before the model is called.
        schema_document = {
            key: value
            for key, value in response_schema.items()
            if key != "name"
        }
        json_schema_payload = {
            "type": "json_schema",
            "name": response_schema.get("name", "analysis_output"),
            "schema": schema_document,
            "strict": strict_json,
        }
        response_payloads = _build_response_payloads(json_schema_payload) + _build_response_payloads(None)
    else:
        response_payloads = _build_response_payloads(None)

    for payload in response_payloads:
        try:
            response = client.responses.create(**payload)
            text = _openai_response_text(response)
            if getattr(response, "status", None) == "incomplete":
                reason = getattr(getattr(response, "incomplete_details", None), "reason", None)
                if reason == "content_filter" or (reason == "max_output_tokens" and text and text.strip()):
                    raise _cut_off(deployment_name, reason, text)
            if text and text.strip():
                return CompletionResult(
                    text=text,
                    thinking=_openai_reasoning_summary(response),
                    settings={**_used_settings("responses", payload), **_reported_settings(response)},
                )
            # A reasoning model can exhaust its budget on reasoning alone and
            # return no visible text; treat that as a failed attempt so we
            # try the next payload/fallback instead of returning nothing.
            response_errors.append(
                RuntimeError(
                    f"Responses API returned no usable output text "
                    f"(status={getattr(response, 'status', None)}, "
                    f"incomplete_reason={getattr(getattr(response, 'incomplete_details', None), 'reason', None)})"
                )
            )
        except ModelCompletionError:
            raise
        except Exception as exc:
            if _is_temporary(exc):
                raise
            response_errors.append(exc)

    chat_errors: list[Exception] = []
    chat_payloads = [
        {
            "model": deployment_name,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        },
        {
            "model": deployment_name,
            "messages": messages,
            "max_completion_tokens": max_tokens,
        },
        {
            "model": deployment_name,
            "messages": messages,
        },
    ]
    if provider_defaults:
        chat_payloads = [
            {"model": deployment_name, "messages": messages, "max_tokens": max_tokens},
            {"model": deployment_name, "messages": messages, "max_completion_tokens": max_tokens},
        ]
    for payload in chat_payloads:
        try:
            response = client.chat.completions.create(**payload)
            text = _openai_chat_text(response)
            finish = getattr(response.choices[0], "finish_reason", None) if getattr(response, "choices", None) else None
            if finish == "content_filter" or (finish == "length" and text and text.strip()):
                raise _cut_off(deployment_name, "content_filter" if finish == "content_filter" else "length", text)
            if text and text.strip():
                # Chat Completions has no reasoning-summary concept.
                return CompletionResult(text=text, thinking=None, settings=_used_settings("chat", payload))
            finish_reason = getattr(response.choices[0], "finish_reason", None) if getattr(response, "choices", None) else None
            chat_errors.append(
                RuntimeError(f"Chat completion returned no usable content (finish_reason={finish_reason})")
            )
        except ModelCompletionError:
            raise
        except Exception as exc:
            if _is_temporary(exc):
                raise
            chat_errors.append(exc)

    response_error_text = " ".join(str(error) for error in response_errors)
    chat_error_text = " ".join(str(error) for error in chat_errors)
    combined_error_text = f"{response_error_text} {chat_error_text}".lower()
    if is_content_filter_error(combined_error_text):
        error_code = "content_filter_blocked"
    elif "no usable" in combined_error_text or "finish_reason=length" in combined_error_text:
        error_code = "reasoning_budget_exhausted"
    else:
        error_code = "completion_failed"

    raise ModelCompletionError(
        f"OpenAI-compatible completion failed for deployment '{deployment_name}'. "
        f"Responses API errors: {[str(error) for error in response_errors]}. "
        f"Chat completions errors: {[str(error) for error in chat_errors]}",
        code=error_code,
    )
