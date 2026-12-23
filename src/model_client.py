"""OpenAI-compatible chat-completions client with fixed inference parameters, structured output and retry policy."""
import os
import time
import urllib.request
from pathlib import Path

from openai import OpenAI


def _resolve_api_key():
    key = os.environ.get("LLM_API_KEY", "").strip()
    if not key:
        key_file = os.environ.get("LLM_API_KEY_FILE", "").strip()
        if not key_file:
            raise RuntimeError("Set LLM_API_KEY or LLM_API_KEY_FILE (see .env.example)")
        key = Path(key_file).expanduser().read_text(encoding="utf-8").strip()
    if not key:
        raise RuntimeError("LLM API key is empty")
    return key


def json_format(name, schema):
    return {"type": "json_schema", "json_schema": {"name": name, "schema": schema, "strict": True}}


class ModelClient:
    def __init__(self):
        self.base_url = os.environ.get("LLM_API_BASE", "").strip().rstrip("/")
        if not self.base_url:
            raise RuntimeError("LLM_API_BASE is not set (see .env.example)")
        self.model = os.environ.get("LLM_MODEL", "agent-model").strip()
        self.temperature = float(os.environ.get("LLM_TEMPERATURE", "0"))
        self.top_p = float(os.environ.get("LLM_TOP_P", "1"))
        seed_raw = os.environ.get("LLM_SEED", "42").strip()
        self.seed = int(seed_raw) if seed_raw else None
        self.disable_thinking = os.environ.get("LLM_DISABLE_THINKING", "1").strip().lower() in ("1", "true", "yes")
        self.timeout = float(os.environ.get("LLM_TIMEOUT", "300"))
        self.max_retries = int(os.environ.get("LLM_MAX_RETRIES", "2"))
        self.backoff = [float(x) for x in os.environ.get("LLM_RETRY_BACKOFF", "5,15").split(",") if x.strip()]
        self._key = _resolve_api_key()
        self._client = OpenAI(base_url=self.base_url, api_key=self._key, timeout=self.timeout, max_retries=0)

    def _sanitize(self, message):
        if self._key:
            message = message.replace(self._key, "***")
        return message[:500]

    def config_dict(self, agent_max_tokens):
        return {
            "model": self.model,
            "endpoint_base_url": self.base_url,
            "temperature": self.temperature,
            "top_p": self.top_p,
            "seed": self.seed,
            "max_tokens": agent_max_tokens,
            "thinking_disabled": self.disable_thinking,
            "thinking_disabled_via": {"chat_template_kwargs": {"enable_thinking": False}} if self.disable_thinking else None,
            "structured_output": "response_format json_schema (strict) for every agent call",
            "timeout_s": self.timeout,
            "retry_policy": {
                "max_retries": self.max_retries,
                "backoff_s": self.backoff,
                "retries_on": "any request error (timeout, connection, 4xx/5xx, empty completion)",
            },
        }

    def chat(self, system_prompt, user_prompt, max_tokens, response_format=None):
        kwargs = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.temperature,
            "top_p": self.top_p,
            "max_tokens": max_tokens,
        }
        if self.seed is not None:
            kwargs["seed"] = self.seed
        if self.disable_thinking:
            kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
        if response_format is not None:
            kwargs["response_format"] = response_format

        started = time.perf_counter()
        last_err = None
        for attempt in range(1, self.max_retries + 2):
            try:
                resp = self._client.chat.completions.create(**kwargs)
                content = ""
                if resp.choices:
                    content = (resp.choices[0].message.content or "").strip()
                if not content:
                    raise RuntimeError("empty completion content")
                usage = getattr(resp, "usage", None)
                return {
                    "ok": True,
                    "content": content,
                    "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
                    "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
                    "attempts": attempt,
                    "latency_s": round(time.perf_counter() - started, 3),
                    "error": None,
                }
            except Exception as exc:
                last_err = {"type": type(exc).__name__, "message": self._sanitize(str(exc)), "attempt": attempt}
                if attempt <= self.max_retries:
                    delay = self.backoff[min(attempt - 1, len(self.backoff) - 1)] if self.backoff else 5.0
                    time.sleep(delay)
        return {
            "ok": False,
            "content": None,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "attempts": self.max_retries + 1,
            "latency_s": round(time.perf_counter() - started, 3),
            "error": last_err,
        }


def check_health(base_url, timeout=10.0):
    root = base_url[:-3] if base_url.endswith("/v1") else base_url
    url = root.rstrip("/") + "/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False
