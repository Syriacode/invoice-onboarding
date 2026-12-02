import json

import httpx
import pytest

from invoices.llm import FakeClient, LLMError, OllamaClient, make_client

MESSAGES = [{"role": "user", "content": "hello"}]
SCHEMA = {"type": "object", "properties": {"category": {"type": "string"}}}


def client_with(handler) -> OllamaClient:
    # No network: the client's requests go to the handler function instead.
    http = httpx.Client(base_url="http://ollama.test", transport=httpx.MockTransport(handler))
    return OllamaClient(model="qwen2.5:3b", http=http)


def test_ollama_request_has_schema_temperature_zero_and_no_streaming() -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "{}"}})

    reply = client_with(handler).chat(MESSAGES, SCHEMA)

    assert reply == "{}"
    assert requests[0].url.path == "/api/chat"
    body = json.loads(requests[0].content)
    assert body["model"] == "qwen2.5:3b"
    assert body["stream"] is False
    assert body["format"] == SCHEMA
    assert body["options"] == {"temperature": 0}
    assert body["messages"] == MESSAGES


def test_a_server_error_becomes_llm_error() -> None:
    with pytest.raises(LLMError):
        client_with(lambda request: httpx.Response(500)).chat(MESSAGES, SCHEMA)


def test_a_connection_error_becomes_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    with pytest.raises(LLMError):
        client_with(handler).chat(MESSAGES, SCHEMA)


def test_a_reply_we_cannot_read_becomes_llm_error() -> None:
    with pytest.raises(LLMError):
        client_with(lambda request: httpx.Response(200, json={"oops": 1})).chat(MESSAGES, SCHEMA)


def test_fake_client_records_calls_and_hands_out_replies_in_order() -> None:
    fake = FakeClient(["first", "second"])
    assert [fake.chat(MESSAGES, SCHEMA), fake.chat(MESSAGES, SCHEMA)] == ["first", "second"]
    assert len(fake.calls) == 2
    with pytest.raises(AssertionError):
        fake.chat(MESSAGES, SCHEMA)


def test_make_client_refuses_an_unknown_provider() -> None:
    with pytest.raises(ValueError):
        make_client("openai", "x")
