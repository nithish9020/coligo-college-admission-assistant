import asyncio
from collections.abc import AsyncIterator
from typing import Any

from openai import AsyncOpenAI

from api.core.config import settings
from api.core.exceptions import DocumentProcessingError
from api.core.logging import get_logger
from api.services.trace import record_llm_call

logger = get_logger(__name__)

# Module-level singleton — genai.Client is stateless and thread-safe.
_gemini_client: Any | None = None


def _get_gemini_client() -> Any:
    """Return (and lazily create) the shared Gemini LLM client."""
    global _gemini_client
    if _gemini_client is None:
        if not settings.GEMINI_API_KEY:
            raise DocumentProcessingError(
                "GEMINI_API_KEY is not configured in the application environment."
            )
        from google import genai

        _gemini_client = genai.Client(api_key=settings.GEMINI_API_KEY)
    return _gemini_client


def _resolve_openai_compatible_config(
    provider_override: str | None = None,
) -> tuple[str, str, str | None]:
    """Resolve (api_key, model, base_url) based on LLM_PROVIDER or override."""
    provider = (provider_override or settings.LLM_PROVIDER or "gemini").lower()
    if provider_override is None and provider == "gemini" and settings.GROQ_API_KEY:
        provider = "groq"

    api_key: str = ""
    model: str = "gpt-4o-mini"
    base_url: str | None = None

    if provider == "groq":
        api_key = (
            settings.GROQ_API_KEY
            or settings.LLM_API_KEY
            or settings.OPENAI_API_KEY
            or ""
        )
        model = settings.LLM_MODEL or "openai/gpt-oss-20b"
        if (
            not model
            or "gemini" in model.lower()
            or "llama" in model.lower()
            or "120b" in model.lower()
        ):
            model = "openai/gpt-oss-20b"
        if model.lower().strip() in ("gpt-oss-20b", "gpt oss 20b", "gpt_oss_20b"):
            model = "openai/gpt-oss-20b"
        base_url = settings.LLM_BASE_URL or "https://api.groq.com/openai/v1"
    elif provider == "deepseek":
        api_key = (
            settings.DEEPSEEK_API_KEY
            or settings.LLM_API_KEY
            or settings.OPENAI_API_KEY
            or ""
        )
        model = settings.LLM_MODEL or "deepseek-chat"
        base_url = settings.LLM_BASE_URL or "https://api.deepseek.com/v1"
    elif provider == "nvidia":
        # Only the NVIDIA key: never send another provider's key to NVIDIA.
        api_key = settings.NVIDIA_API_KEY or ""
        model = settings.LLM_MODEL
        base_url = settings.NVIDIA_BASE_URL
    elif provider == "ollama":
        api_key = settings.LLM_API_KEY or "ollama"
        model = settings.LLM_MODEL or "llama3.2:3b"
        base_url = settings.LLM_BASE_URL or "http://localhost:11434/v1"
    elif provider == "openai":
        api_key = settings.LLM_API_KEY or settings.OPENAI_API_KEY or ""
        model = settings.LLM_MODEL or settings.OPENAI_MODEL or "gpt-4o-mini"
        base_url = settings.LLM_BASE_URL
    else:  # custom / openrouter
        api_key = settings.LLM_API_KEY or settings.OPENAI_API_KEY or ""
        model = settings.LLM_MODEL or "gpt-4o-mini"
        base_url = settings.LLM_BASE_URL

    if not api_key and provider != "ollama":
        raise DocumentProcessingError(
            f"API key for LLM provider '{provider}' is not configured "
            f"(set {provider.upper()}_API_KEY or LLM_API_KEY in .env)."
        )

    return api_key, model, base_url


async def _generate_with_openai_compatible(
    prompt: str, provider_override: str | None = None
) -> str:
    """Generate completions using an OpenAI-compatible endpoint with retries.

    Supports Groq, OpenAI, DeepSeek, Ollama, OpenRouter.
    """
    api_key, model, base_url = _resolve_openai_compatible_config(provider_override)
    client = AsyncOpenAI(api_key=api_key, base_url=base_url)

    active_provider = provider_override or settings.LLM_PROVIDER
    logger.debug(
        "sending_prompt_to_openai_compatible_llm",
        provider=active_provider,
        model=model,
    )

    extra_params: dict[str, Any] = {}
    is_reasoning_model = any(
        m in model.lower() for m in ("oss", "20b", "120b", "o1", "o3", "r1")
    )
    if is_reasoning_model and "groq.com" in (base_url or ""):
        extra_params["reasoning_effort"] = "low"
    max_tokens = 2048 if is_reasoning_model else 1024
    if base_url == settings.NVIDIA_BASE_URL:
        max_tokens = settings.NVIDIA_MAX_TOKENS

    for attempt in range(2):
        try:
            response = await client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=max_tokens,
                **extra_params,
            )
            content = response.choices[0].message.content
            if content:
                text: str = str(content).strip()
                if text:
                    usage = getattr(response, "usage", None)
                    record_llm_call(model, getattr(usage, "total_tokens", None))
                    return text
            raise DocumentProcessingError("LLM returned an empty response.")
        except Exception as e:
            err_str = str(e)
            is_transient = any(
                token in err_str
                for token in ("429", "500", "502", "503", "504", "rate", "overloaded")
            )
            if is_transient and attempt == 0:
                logger.warning(
                    "openai_compatible_transient_error_retrying",
                    attempt=1,
                    error=err_str,
                )
                await asyncio.sleep(2.0)
                continue
            if attempt == 1:
                raise DocumentProcessingError(
                    f"Request to LLM provider '{active_provider}' failed: {err_str}"
                ) from e
            await asyncio.sleep(1.0)

    raise DocumentProcessingError(
        f"Failed to generate response from provider '{active_provider}'"
    )


def _gemini_candidates(*alternatives: str) -> list[str]:
    """Configured model first, then alternatives; pinned when fallback is off."""
    if not settings.LLM_FALLBACK_ENABLED:
        return [settings.GEMINI_MODEL]  # evaluation: one fixed model
    return list(dict.fromkeys([settings.GEMINI_MODEL, *alternatives]))


async def _generate_with_gemini(
    prompt: str, candidate_models: list[str] | None = None
) -> str:
    """Generate response using Google Gemini API with multi-model fallback."""
    from google.genai import types as genai_types

    client = _get_gemini_client()
    deduped_models = candidate_models or _gemini_candidates(
        "gemini-2.5-flash-lite", "gemini-3.5-flash-lite", "gemini-flash-latest"
    )

    last_error: Exception | None = None
    for model_name in deduped_models:
        logger.debug("sending_prompt_to_gemini_llm", model=model_name)
        for attempt in range(2):
            try:

                def _generate(
                    current_client: Any, target_model: str = model_name
                ) -> tuple[str, int | None]:
                    response = current_client.models.generate_content(
                        model=target_model,
                        contents=prompt,
                        config=genai_types.GenerateContentConfig(
                            temperature=0.2,
                            top_p=1.0,
                            max_output_tokens=1024,
                        ),
                    )
                    usage = getattr(response, "usage_metadata", None)
                    return response.text or "", getattr(
                        usage, "total_token_count", None
                    )

                text, tokens = await asyncio.to_thread(_generate, client, model_name)
                if text and text.strip():
                    record_llm_call(model_name, tokens)
                    return text.strip()
                raise DocumentProcessingError(
                    f"Gemini model '{model_name}' returned an empty response."
                )

            except Exception as e:
                last_error = e
                err_str = str(e)
                is_transient = any(
                    token in err_str
                    for token in (
                        "429",
                        "500",
                        "502",
                        "503",
                        "504",
                        "RESOURCE_EXHAUSTED",
                        "UNAVAILABLE",
                        "demand",
                    )
                )
                if is_transient and attempt == 0:
                    logger.warning(
                        "gemini_llm_transient_error_retrying",
                        model=model_name,
                        attempt=1,
                        error=err_str,
                    )
                    await asyncio.sleep(1.5)
                    continue
                logger.warning(
                    "gemini_model_attempt_failed", model=model_name, error=err_str
                )
                break  # Try next candidate model

    if last_error:
        raise DocumentProcessingError(
            f"All Gemini models failed. Last error: {str(last_error)}"
        ) from last_error
    raise DocumentProcessingError("Failed to generate response from Gemini API")


async def generate_response_from_llm(prompt: str) -> str:
    """Generate response with GPT-OSS-20B primary and Gemini failover."""
    primary_provider = (settings.LLM_PROVIDER or "groq").lower()

    if primary_provider == "gemini":
        try:
            return await _generate_with_gemini(prompt)
        except Exception as gemini_err:
            logger.warning(
                "gemini_primary_llm_failed_attempting_failover",
                error=str(gemini_err),
            )
            has_groq = bool(
                settings.GROQ_API_KEY or settings.LLM_API_KEY or settings.OPENAI_API_KEY
            )
            if has_groq and settings.LLM_FALLBACK_ENABLED:
                try:
                    logger.info("failing_over_to_groq_llm")
                    return await _generate_with_openai_compatible(
                        prompt, provider_override="groq"
                    )
                except Exception as groq_err:
                    logger.error(
                        "all_llm_providers_failed",
                        gemini_error=str(gemini_err),
                        groq_error=str(groq_err),
                    )
                    err_summary = f"{gemini_err} | {groq_err}"
                    raise DocumentProcessingError(
                        f"Both Gemini and Groq failover failed: {err_summary}"
                    ) from groq_err
            raise gemini_err
    else:
        try:
            return await _generate_with_openai_compatible(prompt)
        except Exception as openai_err:
            logger.warning(
                "openai_compatible_primary_llm_failed_attempting_failover",
                provider=primary_provider,
                error=str(openai_err),
            )
            if settings.GEMINI_API_KEY and settings.LLM_FALLBACK_ENABLED:
                try:
                    logger.info("failing_over_to_gemini_llm")
                    return await _generate_with_gemini(prompt)
                except Exception as gemini_err:
                    logger.error(
                        "all_llm_providers_failed",
                        openai_error=str(openai_err),
                        gemini_error=str(gemini_err),
                    )
                    err_summary = f"{openai_err} | {gemini_err}"
                    raise DocumentProcessingError(
                        f"Both {primary_provider} and Gemini failed: {err_summary}"
                    ) from gemini_err
            raise openai_err


async def _stream_with_gemini(
    prompt: str, candidate_models: list[str] | None = None
) -> AsyncIterator[str]:
    """Stream response tokens using Gemini API with candidate model failover."""
    from google.genai import types as genai_types

    client = _get_gemini_client()
    deduped_models = candidate_models or _gemini_candidates("gemini-3.8-flash")

    last_error: Exception | None = None
    for model_name in deduped_models:
        logger.debug("streaming_prompt_to_gemini_llm", model=model_name)
        try:
            stream = await client.aio.models.generate_content_stream(
                model=model_name,
                contents=prompt,
                config=genai_types.GenerateContentConfig(
                    temperature=0.2,
                    top_p=1.0,
                    max_output_tokens=1024,
                ),
            )
            yielded = False
            async for chunk in stream:
                text = chunk.text or ""
                if text:
                    yielded = True
                    yield text
            if yielded:
                return
        except Exception as e:
            last_error = e
            logger.warning(
                "gemini_stream_failed_trying_next_model",
                model=model_name,
                error=str(e),
            )
            continue

    if last_error:
        raise DocumentProcessingError(
            f"All Gemini models failed to stream: {str(last_error)}"
        ) from last_error
    raise DocumentProcessingError("Failed to stream response from Gemini API")


async def _stream_with_openai_compatible(
    prompt: str, provider_override: str | None = None
) -> AsyncIterator[str]:
    """Stream response tokens using an OpenAI-compatible endpoint."""
    api_key, model, base_url = _resolve_openai_compatible_config(provider_override)
    client = AsyncOpenAI(api_key=api_key, base_url=base_url)

    active_provider = provider_override or settings.LLM_PROVIDER
    logger.debug(
        "streaming_prompt_to_openai_compatible_llm",
        provider=active_provider,
        model=model,
    )

    extra_params: dict[str, Any] = {}
    is_reasoning_model = any(
        m in model.lower() for m in ("oss", "20b", "120b", "o1", "o3", "r1")
    )
    if is_reasoning_model and "groq.com" in (base_url or ""):
        extra_params["reasoning_effort"] = "low"
    max_tokens = 2048 if is_reasoning_model else 1024
    if base_url == settings.NVIDIA_BASE_URL:
        max_tokens = settings.NVIDIA_MAX_TOKENS

    response = await client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
        max_tokens=max_tokens,
        stream=True,
        **extra_params,
    )
    async for chunk in response:
        if chunk.choices and chunk.choices[0].delta.content:
            yield str(chunk.choices[0].delta.content)


async def generate_stream_from_llm(prompt: str) -> AsyncIterator[str]:
    """Stream response tokens with GPT-OSS-20B primary and Gemini failover."""
    primary_provider = (settings.LLM_PROVIDER or "groq").lower()

    if primary_provider == "gemini":
        try:
            async for token in _stream_with_gemini(prompt):
                yield token
            return
        except Exception as gemini_err:
            logger.warning(
                "gemini_primary_stream_failed_attempting_failover",
                error=str(gemini_err),
            )
            has_groq = bool(
                settings.GROQ_API_KEY or settings.LLM_API_KEY or settings.OPENAI_API_KEY
            )
            if has_groq and settings.LLM_FALLBACK_ENABLED:
                logger.info("failing_over_to_groq_streaming")
                async for token in _stream_with_openai_compatible(
                    prompt, provider_override="groq"
                ):
                    yield token
                return
            raise gemini_err
    else:
        try:
            async for token in _stream_with_openai_compatible(prompt):
                yield token
            return
        except Exception as openai_err:
            logger.warning(
                "openai_compatible_stream_failed_attempting_failover",
                provider=primary_provider,
                error=str(openai_err),
            )
            if settings.GEMINI_API_KEY and settings.LLM_FALLBACK_ENABLED:
                logger.info("failing_over_to_gemini_streaming")
                async for token in _stream_with_gemini(prompt):
                    yield token
                return
            raise openai_err
