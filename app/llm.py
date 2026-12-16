"""Minimal client for any OpenAI-compatible chat endpoint.

Default: Groq free tier running OpenAI's open-weight gpt-oss-120b (Apache 2.0).
Swap to a fully local, zero-account setup with Ollama by setting
LLM_BASE_URL=http://localhost:11434/v1 and LLM_MODEL=gpt-oss:20b.

Reliability features: JSON mode, rate-limit backoff (honours Retry-After),
one "repair" retry when the model returns invalid JSON, then a smaller
fallback model. Every call's token usage is counted so the UI can show the
real cost of a run.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field

import httpx


class LLMError(RuntimeError):
    pass


@dataclass
class Usage:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    retries: int = 0
    fallbacks: int = 0
    models: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"calls": self.calls, "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
                "total_tokens": self.prompt_tokens + self.completion_tokens,
                "retries": self.retries, "fallbacks": self.fallbacks, "models": self.models}


def config() -> dict:
    return {
        "base_url": os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/"),
        "api_key": os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY", ""),
        "model": os.getenv("LLM_MODEL", "openai/gpt-oss-120b"),
        "fallback_model": os.getenv("LLM_FALLBACK_MODEL", "openai/gpt-oss-20b"),
        "provider": os.getenv("LLM_PROVIDER", "openai_compatible"),
    }


def _extract_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise


class LLMClient:
    def __init__(self, api_key: str | None = None, mock=None):
        self.cfg = config()
        if api_key:  # judge/founder supplied their own free key for this request only
            self.cfg["api_key"] = api_key
        self.usage = Usage()
        self.mock = mock  # callable(system, user) -> dict, used by tests only
        if self.mock is None and self.cfg["provider"] == "mock":
            from app.mock_llm import mock_response
            self.mock = mock_response

    def _post(self, model: str, messages: list[dict], temperature: float, effort: str = "low") -> str:
        headers = {"Content-Type": "application/json"}
        if self.cfg["api_key"]:
            headers["Authorization"] = f"Bearer {self.cfg['api_key']}"
        body = {"model": model, "messages": messages, "temperature": temperature,
                "response_format": {"type": "json_object"}, "max_tokens": 4096}
        if "gpt-oss" in model:  # reasoning model: keep thinking short so the free-tier budget lasts
            body["reasoning_effort"] = effort
        for attempt in range(4):
            try:
                r = httpx.post(f"{self.cfg['base_url']}/chat/completions", json=body,
                               headers=headers, timeout=90)
            except httpx.HTTPError as e:
                if attempt == 3:
                    raise LLMError(f"Network error talking to the model: {e}") from e
                self.usage.retries += 1
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code == 429 or r.status_code >= 500:
                if attempt == 3:
                    raise LLMError(f"Model provider busy ({r.status_code}). Free-tier limit reached; wait a minute and retry.")
                wait = float(r.headers.get("retry-after", 0) or 0) or 3 * (attempt + 1)
                self.usage.retries += 1
                time.sleep(min(wait, 25))
                continue
            if r.status_code in (401, 403):
                raise LLMError("The API key was rejected. Check LLM_API_KEY / GROQ_API_KEY, or paste your own free key in Settings.")
            if r.status_code >= 400:
                raise LLMError(f"Model request failed ({r.status_code}): {r.text[:300]}")
            data = r.json()
            u = data.get("usage") or {}
            self.usage.calls += 1
            self.usage.prompt_tokens += int(u.get("prompt_tokens", 0))
            self.usage.completion_tokens += int(u.get("completion_tokens", 0))
            self.usage.models[model] = self.usage.models.get(model, 0) + 1
            return data["choices"][0]["message"]["content"]
        raise LLMError("Model request failed after retries.")

    def json_call(self, system: str, user: str, temperature: float = 0.1, effort: str = "low") -> dict:
        if self.mock:
            self.usage.calls += 1
            self.usage.models["mock"] = self.usage.models.get("mock", 0) + 1
            return self.mock(system, user)
        if not self.cfg["api_key"] and "localhost" not in self.cfg["base_url"]:
            raise LLMError("No API key configured. Set GROQ_API_KEY (free at console.groq.com) or paste one in Settings.")

        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        last_err: Exception | None = None
        for model in (self.cfg["model"], self.cfg["fallback_model"]):
            if model != self.cfg["model"]:
                self.usage.fallbacks += 1
            try:
                text = self._post(model, messages, temperature, effort)
                try:
                    return _extract_json(text)
                except (json.JSONDecodeError, ValueError):
                    self.usage.retries += 1
                    repair = messages + [{"role": "assistant", "content": text[:4000]},
                                         {"role": "user", "content": "That was not valid JSON. Return ONLY the corrected JSON object."}]
                    return _extract_json(self._post(model, repair, 0.0))
            except LLMError as e:
                if "rejected" in str(e) or "No API key" in str(e):
                    raise
                last_err = e
            except (json.JSONDecodeError, ValueError) as e:
                last_err = LLMError(f"Model returned unreadable output twice: {e}")
        raise last_err or LLMError("Model call failed.")
