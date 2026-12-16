"""Local Ollama client with JSON-schema-constrained output, validation, retry, timeout
and bounded concurrency. No request ever leaves the configured local endpoint."""
import json
import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable, Generic, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    code = "llm_error"


class LLMUnavailable(LLMError):
    code = "llm_unavailable"


class LLMTimeout(LLMError):
    code = "llm_timeout"


class LLMInvalidResponse(LLMError):
    code = "llm_invalid_response"


@dataclass
class LLMConfig:
    model: str
    base_url: str
    temperature: float = 0.0
    num_ctx: int = 8192
    timeout: int = 300
    max_retries: int = 2
    max_concurrency: int = 1


@dataclass
class LLMResult(Generic[T]):
    data: T
    model: str
    model_version: str | None
    duration_ms: int
    attempts: int


_semaphores: dict[int, threading.BoundedSemaphore] = {}
_sem_lock = threading.Lock()
_version_cache: dict[str, str | None] = {}


def _semaphore(n: int) -> threading.BoundedSemaphore:
    with _sem_lock:
        if n not in _semaphores:
            _semaphores[n] = threading.BoundedSemaphore(n)
        return _semaphores[n]


class OllamaClient:
    def __init__(self, cfg: LLMConfig):
        self.cfg = cfg

    @property
    def model(self) -> str:
        return self.cfg.model

    # ---------------------------------------------------------------- info
    def list_models(self) -> list[dict]:
        r = httpx.get(f"{self.cfg.base_url}/api/tags", timeout=10)
        r.raise_for_status()
        return r.json().get("models", [])

    def running(self) -> list[dict]:
        r = httpx.get(f"{self.cfg.base_url}/api/ps", timeout=10)
        r.raise_for_status()
        return r.json().get("models", [])

    def model_version(self) -> str | None:
        if self.cfg.model not in _version_cache:
            try:
                digest = next((m.get("digest") for m in self.list_models() if m.get("name") == self.cfg.model), None)
                _version_cache[self.cfg.model] = digest[:12] if digest else None
            except httpx.HTTPError:
                return None
        return _version_cache[self.cfg.model]

    # ---------------------------------------------------------------- inference
    def structured(self, system: str, user: str, schema: type[T]) -> LLMResult[T]:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        attempts = 0
        last_err: Exception | None = None
        started = time.monotonic()
        while attempts <= self.cfg.max_retries:
            attempts += 1
            content = ""
            try:
                with _semaphore(self.cfg.max_concurrency):
                    resp = httpx.post(
                        f"{self.cfg.base_url}/api/chat",
                        json={
                            "model": self.cfg.model,
                            "messages": messages,
                            "stream": False,
                            "format": schema.model_json_schema(),
                            "keep_alive": "15m",
                            "options": {"temperature": self.cfg.temperature, "num_ctx": self.cfg.num_ctx},
                        },
                        timeout=httpx.Timeout(self.cfg.timeout, connect=10),
                    )
                if resp.status_code == 404:
                    raise LLMUnavailable(f"Model '{self.cfg.model}' is not installed in Ollama (ollama pull {self.cfg.model})")
                resp.raise_for_status()
                body = resp.json()
                content = body.get("message", {}).get("content", "")
                log.info("LLM %s %s: prompt %s tok / %.1fs, output %s tok / %.1fs", self.cfg.model, schema.__name__,
                         body.get("prompt_eval_count"), (body.get("prompt_eval_duration") or 0) / 1e9,
                         body.get("eval_count"), (body.get("eval_duration") or 0) / 1e9)
                data = schema.model_validate_json(content)
                return LLMResult(data=data, model=self.cfg.model, model_version=self.model_version(),
                                 duration_ms=int((time.monotonic() - started) * 1000), attempts=attempts)
            except (ValidationError, json.JSONDecodeError) as exc:
                last_err = exc
                log.warning("LLM invalid JSON (attempt %s): %s", attempts, str(exc)[:300])
                messages = messages[:2] + [
                    {"role": "assistant", "content": content[:4000]},
                    {"role": "user", "content": f"The previous output failed validation: {str(exc)[:500]}. "
                                                f"Return only JSON that matches the schema."},
                ]
            except httpx.TimeoutException as exc:
                last_err = LLMTimeout(f"LLM request timed out after {self.cfg.timeout}s")
                log.warning("LLM timeout (attempt %s): %s", attempts, exc)
            except httpx.ConnectError as exc:
                last_err = LLMUnavailable(f"Ollama is not reachable at {self.cfg.base_url}")
                log.warning("LLM connect error (attempt %s): %s", attempts, exc)
            except httpx.HTTPStatusError as exc:
                last_err = LLMError(f"Ollama error {exc.response.status_code}: {exc.response.text[:200]}")
            if attempts <= self.cfg.max_retries:
                time.sleep(min(2 ** attempts, 20))
        if isinstance(last_err, LLMError):
            raise last_err
        raise LLMInvalidResponse(f"LLM returned invalid output after {attempts} attempts: {str(last_err)[:300]}")


# ------------------------------------------------------------------ factory (overridable in tests)

def config_for_workspace(db, workspace_id) -> LLMConfig:
    from sqlalchemy import select

    from app.models import AIModelSetting
    s = get_settings()
    row = db.scalar(select(AIModelSetting).where(AIModelSetting.workspace_id == workspace_id))
    if not row:
        return LLMConfig(model=s.default_llm_model, base_url=s.ollama_base_url, timeout=s.llm_timeout_seconds,
                         max_retries=s.llm_max_retries)
    return LLMConfig(model=row.model_name, base_url=s.ollama_base_url, temperature=float(row.temperature),
                     num_ctx=row.num_ctx, timeout=row.request_timeout_seconds, max_retries=row.max_retries,
                     max_concurrency=row.max_concurrency)


_factory: Callable[[LLMConfig], OllamaClient] = OllamaClient


def set_llm_factory(factory: Callable[[LLMConfig], object] | None) -> None:
    global _factory
    _factory = factory or OllamaClient


def get_llm(db, workspace_id):
    return _factory(config_for_workspace(db, workspace_id))
