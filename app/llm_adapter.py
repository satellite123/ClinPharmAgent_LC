import hashlib
import json
from datetime import datetime, timezone

from openai import OpenAI

from .config import get_settings


class LLMError(Exception):
    """Контролируемая ошибка: таймаут, сбой провайдера, нет ключа или фикстуры."""


def _key(messages, params) -> str:
    payload = json.dumps({"m": messages, "p": params},
                         ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class CloudRuAdapter:
    def __init__(self):
        self.cfg = get_settings()
        if not self.cfg.api_key:
            raise LLMError("no_api_key")
        self.client = OpenAI(api_key=self.cfg.api_key, base_url=self.cfg.base_url)

    def complete(self, messages, **params):
        try:
            r = self.client.chat.completions.create(
                model=self.cfg.model, messages=messages,
                timeout=self.cfg.timeout, **params)
            text = (r.choices[0].message.content or "").strip()
            tokens = r.usage.total_tokens if r.usage else 0
        except Exception as e:
            raise LLMError(f"provider_failed:{type(e).__name__}") from None
        if self.cfg.record:
            self._record(messages, params, text, tokens)
        return text, tokens

    def _record(self, messages, params, text, tokens):
        path = self.cfg.fixtures_path
        path.parent.mkdir(parents=True, exist_ok=True)
        data = json.loads(path.read_text("utf-8")) if path.exists() else {}
        data[_key(messages, params)] = {
            "text": text, "tokens": tokens,
            "meta": {"model": self.cfg.model,
                     "prompt_version": self.cfg.prompt_version,
                     "params": params,
                     "recorded_at": datetime.now(timezone.utc).isoformat()},
        }
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")


class FakeAdapter:
    """Воспроизводит ранее записанные ответы. Без сети и ключа."""

    def __init__(self):
        path = get_settings().fixtures_path
        self.data = json.loads(path.read_text("utf-8")) if path.exists() else {}

    def complete(self, messages, **params):
        rec = self.data.get(_key(messages, params))
        if rec is None:
            raise LLMError("fake_no_fixture")
        return rec["text"], rec["tokens"]


def get_adapter():
    return CloudRuAdapter() if get_settings().backend == "cloudru" else FakeAdapter()
