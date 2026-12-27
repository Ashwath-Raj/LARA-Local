from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from backend.app.adapters.gemini import GeminiDeveloperAdapter
from backend.app.adapters.model_base import ModelResponseError, ModelTimeoutError, ModelUnavailableError
from backend.app.adapters.model_manager import ModelManager
from backend.app.adapters.ollama import OllamaAdapter
from backend.app.domain.models import Principal
from backend.app.repositories.base import InMemoryRepository


@pytest.mark.asyncio
async def test_ollama_adapter_text_and_structured_retry():
    adapter = OllamaAdapter(base_url="http://127.0.0.1:11434", model="gemma4:e2b-it-q4_K_M")

    # 1. Text generation
    mock_resp = MagicMock(status_code=200)
    mock_resp.json.return_value = {"message": {"content": "Hello from local Gemma"}}

    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=mock_resp)):
        res = await adapter.generate_text([{"role": "user", "content": "Hi"}])
        assert res.content == "Hello from local Gemma"
        assert res.is_local is True
        assert res.provider == "ollama"

    # 2. Structured generation with 1 malformed attempt then valid JSON
    bad_resp = MagicMock(status_code=200)
    bad_resp.json.return_value = {"message": {"content": "not json"}}
    good_resp = MagicMock(status_code=200)
    good_resp.json.return_value = {"message": {"content": '{"agent": "research_agent", "evidence": []}'}}

    with patch("httpx.AsyncClient.post", new=AsyncMock(side_effect=[bad_resp, good_resp])):
        parsed = await adapter.generate_structured(
            [{"role": "user", "content": "Extract"}],
            schema={"type": "object"},
        )
        assert parsed["agent"] == "research_agent"


@pytest.mark.asyncio
async def test_ollama_adapter_errors():
    adapter = OllamaAdapter(base_url="http://127.0.0.1:11434", model="gemma4:e2b-it-q4_K_M")

    with patch("httpx.AsyncClient.post", new=AsyncMock(side_effect=httpx.ConnectError("refused"))):
        with pytest.raises(ModelUnavailableError, match="ollama serve"):
            await adapter.generate_text([{"role": "user", "content": "Hi"}])

    with patch("httpx.AsyncClient.post", new=AsyncMock(side_effect=httpx.ReadTimeout("timeout"))):
        with pytest.raises(ModelTimeoutError):
            await adapter.generate_text([{"role": "user", "content": "Hi"}])

    empty_resp = MagicMock(status_code=200)
    empty_resp.json.return_value = {"message": {"content": "   "}}
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=empty_resp)):
        with pytest.raises(ModelResponseError, match="empty response"):
            await adapter.generate_text([{"role": "user", "content": "Hi"}])


@pytest.mark.asyncio
async def test_gemini_developer_adapter_mocked_sdk_and_secret_redaction():
    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = SimpleNamespace(text="Gemini Developer response")

    adapter = GeminiDeveloperAdapter(api_key="AIzaFakeTestKey123456", model="gemini-3.8-flash", client=fake_client)
    res = await adapter.generate_text([{"role": "user", "content": "Hello"}])
    assert res.content == "Gemini Developer response"
    assert res.is_local is False
    assert res.provider == "gemini"

    # Verify secret is redacted if SDK exception contains key
    fake_client.models.generate_content.side_effect = RuntimeError("Error with AIzaFakeTestKey123456")
    with pytest.raises(ModelUnavailableError) as exc_info:
        await adapter.generate_text([{"role": "user", "content": "Hello"}])
    assert "AIzaFakeTestKey123456" not in str(exc_info.value)

    # Empty key raises ModelUnavailableError
    unconfigured = GeminiDeveloperAdapter(api_key="", model="gemini-3.8-flash")
    with pytest.raises(ModelUnavailableError, match="GEMINI_API_KEY"):
        await unconfigured.generate_text([{"role": "user", "content": "Hello"}])


def test_model_manager_provider_selection(monkeypatch):
    from backend.app.core.config import settings

    repo = InMemoryRepository()
    manager = ModelManager(repo=repo)
    principal = Principal(principal_id="usr_admin_01", display_name="Admin", roles=["runtime_admin"])

    assert manager.get_active_provider() == "ollama"

    # Cannot switch to Gemini without key
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    with pytest.raises(ModelUnavailableError):
        manager.set_active_provider("gemini", principal)

    # Can switch when key is configured
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key-present")
    info = manager.set_active_provider("gemini", principal)
    assert info["active_provider"] == "gemini"
    assert manager.get_active_provider() == "gemini"
