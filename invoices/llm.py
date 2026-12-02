"""A small LLM client: one Protocol, a real Ollama client, and a fake one for tests.

Invoice text only goes to a model on this PC (R17), so there is no other provider.
"""

from collections.abc import Sequence
from typing import Any, Protocol

import httpx

Message = dict[str, str]  # {"role": "system" | "user" | "assistant", "content": "..."}

# What the fake says when it is given no replies: the same shape the real model must return.
DEFAULT_REPLY = '{"category": "other", "reason": "Fake provider: no model was called."}'


class LLMError(Exception):
    """The model could not be reached, or sent a reply we cannot read."""


class LLMClient(Protocol):
    model: str

    def chat(self, messages: Sequence[Message], schema: dict[str, Any]) -> str:
        """Send the messages; return the model's reply text, shaped by the JSON schema."""
        ...


class OllamaClient:
    def __init__(
        self,
        model: str,
        base_url: str = "http://localhost:11434",
        timeout: float = 120.0,
        http: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self._http = http or httpx.Client(base_url=base_url, timeout=timeout)

    def chat(self, messages: Sequence[Message], schema: dict[str, Any]) -> str:
        body = {
            "model": self.model,
            "messages": list(messages),
            "stream": False,  # one JSON answer, not a stream of pieces
            "format": schema,  # structured output: the reply must fit this JSON schema
            "options": {"temperature": 0},  # 0 = the most likely answer, the least random
        }
        try:
            response = self._http.post("/api/chat", json=body)
            response.raise_for_status()
            return str(response.json()["message"]["content"])
        except httpx.HTTPError as exc:
            raise LLMError(f"ollama request failed: {exc}") from exc
        except (ValueError, KeyError, TypeError) as exc:
            raise LLMError(f"ollama sent a reply we cannot read: {exc!r}") from exc


class FakeClient:
    """Plays a model in tests. Records every call in `calls`.

    `replies` are handed out in order (an Exception in the list is raised). Without `replies`,
    every call gets `default`.
    """

    def __init__(
        self, replies: Sequence[str | Exception] | None = None, default: str = DEFAULT_REPLY
    ) -> None:
        self.model = "fake"
        self.calls: list[list[Message]] = []
        self._replies = None if replies is None else list(replies)
        self._default = default

    def chat(self, messages: Sequence[Message], schema: dict[str, Any]) -> str:
        self.calls.append(list(messages))
        if self._replies is None:
            return self._default
        if not self._replies:
            raise AssertionError("FakeClient ran out of replies")
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def make_client(provider: str, model: str) -> LLMClient:
    if provider == "ollama":
        return OllamaClient(model)
    if provider == "fake":
        return FakeClient()
    raise ValueError(f"unknown provider: {provider!r}")
