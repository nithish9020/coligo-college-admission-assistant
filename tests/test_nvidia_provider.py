"""LLM_PROVIDER=nvidia: right endpoint, right key, no silent model switch."""

import pytest

from api.core.config import settings
from api.core.exceptions import DocumentProcessingError
from api.services import llm_service
from api.services.agent import llm_factory

MODEL = "moonshotai/kimi-k3.1-pro"


@pytest.fixture(autouse=True)
def nvidia(monkeypatch):
    for name, value in {
        "LLM_PROVIDER": "nvidia",
        "LLM_MODEL": MODEL,
        "NVIDIA_API_KEY": "nvidia-test",
        "GROQ_API_KEY": "groq-test",
        "GEMINI_API_KEY": "gemini-test",
        "LLM_FALLBACK_ENABLED": False,
    }.items():
        monkeypatch.setattr(settings, name, value)


def test_rag_pipeline_uses_nvidia_endpoint_and_key():
    assert llm_service._resolve_openai_compatible_config() == (
        "nvidia-test",
        MODEL,
        settings.NVIDIA_BASE_URL,
    )


def test_agent_uses_nvidia_without_fallback():
    llm = llm_factory.get_agent_chat_model()
    assert type(llm).__name__ == "ChatOpenAI"
    assert llm.model_name == MODEL
    assert llm.openai_api_base == settings.NVIDIA_BASE_URL
    assert llm.openai_api_key.get_secret_value() == "nvidia-test"


def test_missing_key_errors_instead_of_using_another_provider(monkeypatch):
    monkeypatch.setattr(settings, "NVIDIA_API_KEY", None)
    monkeypatch.setattr(settings, "LLM_API_KEY", "other-test")
    with pytest.raises(DocumentProcessingError):
        llm_service._resolve_openai_compatible_config()
    with pytest.raises(DocumentProcessingError):
        llm_factory.get_agent_chat_model()
