"""Model adapters (spec §13). One configured provider; calls are counted and capped.

- OllamaAdapter: local/self-hosted Ollama (/api/chat, JSON mode). Runs fine on a Sprite CPU.
- OpenAICompatAdapter: any OpenAI-compatible endpoint, e.g. the Sprites OpenRouter connector
  gateway (no key inside the Sprite) or a direct provider with RENAT_OPENAI_API_KEY.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request


class ModelError(RuntimeError):
    pass


class BudgetExhausted(RuntimeError):
    pass


class _Base:
    def __init__(self, model: str, max_calls: int, timeout: int = 900):
        self.model, self.max_calls, self.timeout = model, max_calls, timeout
        self.calls = 0
        self.usage = []   # [{"call": n, "ms": .., "prompt_tokens": .., "completion_tokens": ..}]

    def _check_budget(self):
        if self.calls >= self.max_calls:
            raise BudgetExhausted(f"model call budget exhausted ({self.max_calls})")
        self.calls += 1

    def _post(self, url: str, payload: dict, headers: dict) -> dict:
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                     headers={"Content-Type": "application/json", **headers})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise ModelError(f"model HTTP {e.code}: {e.read()[:300]!r}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            raise ModelError(f"model unreachable: {e}") from None

    def describe(self) -> dict:
        return {"provider": self.provider, "model": self.model, "calls": self.calls, "usage": self.usage}


class OllamaAdapter(_Base):
    provider = "ollama"

    def __init__(self, model: str, url: str, max_calls: int, timeout: int | None = None):
        # Disclosed overrides for slow in-Sprite CPU inference: RENAT_MODEL_TIMEOUT_S, RENAT_OLLAMA_NUM_CTX.
        super().__init__(model, max_calls, timeout or int(os.environ.get("RENAT_MODEL_TIMEOUT_S") or 900))
        self.num_ctx = int(os.environ.get("RENAT_OLLAMA_NUM_CTX") or 8192)
        self.url = url.rstrip("/")

    def complete(self, system: str, user: str, temperature: float = 0.2) -> str:
        self._check_budget()
        t0 = time.monotonic()
        data = self._post(f"{self.url}/api/chat", {
            "model": self.model, "stream": False, "format": "json",
            "options": {"temperature": temperature, "num_ctx": self.num_ctx},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}, {})
        self.usage.append({"call": self.calls, "ms": int((time.monotonic() - t0) * 1000),
                           "prompt_tokens": data.get("prompt_eval_count"),
                           "completion_tokens": data.get("eval_count"), "num_ctx": self.num_ctx,
                           "load_ms": int((data.get("load_duration") or 0) / 1e6),
                           "prompt_eval_ms": int((data.get("prompt_eval_duration") or 0) / 1e6),
                           "eval_ms": int((data.get("eval_duration") or 0) / 1e6)})
        content = (data.get("message") or {}).get("content")
        if not isinstance(content, str):
            raise ModelError("ollama response missing message content")
        return content


class OpenAICompatAdapter(_Base):
    provider = "openai-compatible"

    def __init__(self, model: str, base_url: str, max_calls: int, api_key: str | None = None, timeout: int = 300):
        super().__init__(model, max_calls, timeout)
        if not base_url:
            raise ModelError("RENAT_OPENAI_BASE_URL not configured")
        self.base = base_url.rstrip("/")
        self.key = api_key

    def complete(self, system: str, user: str, temperature: float = 0.2) -> str:
        self._check_budget()
        t0 = time.monotonic()
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        data = self._post(f"{self.base}/chat/completions", {
            "model": self.model, "temperature": temperature, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}, headers)
        u = data.get("usage") or {}
        self.usage.append({"call": self.calls, "ms": int((time.monotonic() - t0) * 1000),
                           "prompt_tokens": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens"),
                           "cost": u.get("cost")})
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ModelError("malformed chat completion response") from None


def make_adapter(settings, max_calls: int):
    if settings.model_provider == "ollama":
        return OllamaAdapter(settings.model, settings.ollama_url, max_calls)
    if settings.model_provider == "openai-compatible":
        return OpenAICompatAdapter(settings.model, settings.openai_base_url, max_calls,
                                   os.environ.get("RENAT_OPENAI_API_KEY") or None)
    raise ModelError(f"unknown model provider {settings.model_provider!r}")
