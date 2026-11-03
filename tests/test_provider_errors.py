"""Real transport/SDK exception types must stay inside the provider boundary."""
import json
import sys
import time
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobhunt import llm, providers
from jobhunt.fetch import Job


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-test-key")
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-test-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-anthropic-test-key")
    monkeypatch.setattr(time, "sleep", Mock())
    post = Mock(side_effect=AssertionError("Unexpected HTTP request"))
    monkeypatch.setattr(providers.requests, "post", post)
    return post


def response_for(provider, text="reply"):
    if provider.name == "gemini":
        body = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}]}
    elif provider.name == "ollama":
        body = {"message": {"content": text}}
    else:
        body = {"choices": [{"message": {"content": text}}]}
    return Mock(status_code=200, text=json.dumps(body), json=Mock(return_value=body))


@pytest.mark.parametrize("factory", [providers.GeminiProvider, providers.GroqProvider,
                                    providers.OpenAICompatProvider, providers.OllamaProvider])
def test_disconnected_request_retries_then_returns_reply(factory, offline):
    provider = factory()
    offline.side_effect = [requests.ConnectionError("Connection aborted: remote end closed connection"),
                           response_for(provider)]
    assert provider.complete("test-model", "system", "user", 100) == "reply"
    assert offline.call_count == 2
    assert offline.call_args_list[0] == offline.call_args_list[1]
    time.sleep.assert_called_once_with(1)


@pytest.mark.parametrize("factory", [providers.GeminiProvider, providers.GroqProvider,
                                    providers.OpenAICompatProvider, providers.OllamaProvider])
@pytest.mark.parametrize("failure", [requests.ConnectionError, requests.Timeout])
def test_exhausted_network_retries_raise_safe_llm_error(factory, failure, offline, capsys):
    provider = factory()
    offline.side_effect = failure("https://example.invalid?key=private-value")
    with pytest.raises(providers.LLMError) as caught:
        provider.complete("test-model", "system", "user", 100)
    assert offline.call_count == 3
    assert time.sleep.call_count == 2
    assert "private-value" not in str(caught.value)
    assert "private-value" not in capsys.readouterr().out


def test_gemini_pdf_extraction_also_retries_connection_failures(offline):
    provider = providers.GeminiProvider()
    offline.side_effect = [requests.ConnectionError("remote disconnected"), response_for(provider, "{}")]
    assert provider.complete_document("test-model", "extract profile", b"%PDF-test", 100) == "{}"
    assert offline.call_count == 2


def test_permanent_http_error_is_not_retried(offline):
    offline.side_effect = None
    offline.return_value = Mock(status_code=401, text="Invalid credentials")
    with pytest.raises(providers.LLMError, match="HTTP 401"):
        providers.GeminiProvider().complete("test-model", "system", "user", 100)
    assert offline.call_count == 1
    time.sleep.assert_not_called()


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_temporary_server_failure_retries_then_succeeds(status, offline):
    provider = providers.GeminiProvider()
    failure = Mock(status_code=status, text="Temporarily unavailable")
    offline.side_effect = [failure, response_for(provider)]
    assert provider.complete("test-model", "system", "user", 100) == "reply"
    assert offline.call_count == 2
    failure.close.assert_called_once()
    time.sleep.assert_called_once_with(1)


def test_persistent_server_failure_stops_after_three_attempts(offline):
    offline.side_effect = None
    offline.return_value = Mock(status_code=503, text="High demand")
    with pytest.raises(providers.LLMError, match="HTTP 503"):
        providers.GeminiProvider().complete("test-model", "system", "user", 100)
    assert offline.call_count == 3
    assert time.sleep.call_count == 2


def test_screening_continues_after_a_batch_exhausts_network_retries(offline):
    jobs = [Job(f"test:acme:{i}", "test", "Acme", "Engineer Intern", "India",
                f"https://example.invalid/{i}", "Python") for i in range(2)]
    reply = json.dumps([{"job_id": jobs[1].job_id, "score": 8, "reason": "fits"}])
    provider = providers.GeminiProvider()
    offline.side_effect = [requests.ConnectionError("remote disconnected") for _ in range(3)] + \
                          [response_for(provider, reply)]
    llm.screen(jobs, {}, batch_size=1, provider=provider, model="test-model")
    assert jobs[0].score is None
    assert jobs[1].score == 8
    assert offline.call_count == 4


@pytest.mark.parametrize("document", [False, True])
@pytest.mark.parametrize("kind", ["connection", "rate_limit"])
def test_anthropic_sdk_errors_become_llm_errors(monkeypatch, document, kind):
    anthropic = pytest.importorskip("anthropic")
    request = Mock()
    if kind == "rate_limit":
        response = Mock(status_code=429, headers={}, request=request)
        error = anthropic.RateLimitError("private-sdk-message", response=response, body={})
    else:
        error = anthropic.APIConnectionError(request=request)
    client = Mock()
    client.messages.create.side_effect = error
    monkeypatch.setattr(providers.AnthropicProvider, "_client", lambda self: client)
    provider = providers.AnthropicProvider()
    with pytest.raises(providers.LLMError) as caught:
        if document:
            provider.complete_document("test-model", "profile", b"%PDF-test", 100)
        else:
            provider.complete("test-model", "system", "user", 100)
    assert "private-sdk-message" not in str(caught.value)
    if kind == "rate_limit":
        assert "429" in str(caught.value)
    client.messages.create.assert_called_once()
