"""Centralised Prompt Manager: the only way application code talks to the LLM.

    pm = get_prompt_manager(db, workspace_id)
    run = pm.run("column_mapping", {...})        # -> PromptRun(data=<validated Pydantic model>, ...)

For each call it:
  1. resolves the active prompt (workspace custom version, else the file default in backend/prompts/),
  2. validates the injected data against the prompt's input_schema (JSON Schema),
  3. renders a JSON system message (role, objective, context, instructions, rules, examples, policy)
     and a JSON user message {"task", "input"} carrying the untrusted data,
  4. sends it to the local Ollama model with `format` = output_schema,
  5. validates the answer with JSON Schema and the Pydantic contract (retrying with the error on failure),
  6. records prompt version, model version, status, attempts, tokens and duration in ai_call_logs.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Callable, Iterable, Iterator

from pydantic import BaseModel
from sqlalchemy import select

from app.services.llm.client import LLMError, LLMInvalidResponse, get_llm
from app.services.llm.prompt_registry import PromptTemplate, default_prompt, validate_prompt_document

log = logging.getLogger(__name__)

STATUS_BY_CODE = {"llm_invalid_response": "invalid_response", "llm_timeout": "timeout", "llm_unavailable": "unavailable",
                  "prompt_input_invalid": "input_invalid"}


class PromptInputError(LLMError):
    """The data a caller tried to inject does not satisfy the prompt's input_schema."""
    code = "prompt_input_invalid"


@dataclass
class PromptRun:
    data: BaseModel
    prompt_id: str
    prompt_version: str
    prompt_source: str
    model: str
    model_version: str | None
    duration_ms: int
    attempts: int
    prompt_tokens: int = 0
    output_tokens: int = 0
    raw: str | None = None
    called_llm: bool = True

    @property
    def tag(self) -> str:
        return f"{self.prompt_id}@{self.prompt_version}"


def normalise(data) -> dict:
    """JSON round trip: Decimals, dates and UUIDs become strings, so schema validation sees what the model sees."""
    return json.loads(json.dumps(data, ensure_ascii=False, default=str))


def log_call(workspace_id, *, prompt_id: str, prompt_version: str, prompt_source: str, engine: str, model: str | None,
             model_version: str | None, status: str, error_code: str | None, attempts: int, duration_ms: int,
             prompt_tokens: int, output_tokens: int, item_count: int | None, case_id=None) -> None:
    """Written in its own short session so a caller's rollback never loses the record (and logging never breaks processing)."""
    if workspace_id is None:
        return
    try:
        from app.db.session import SessionLocal
        from app.models import AICallLog
        with SessionLocal() as s:
            s.add(AICallLog(workspace_id=workspace_id, case_id=case_id, prompt_id=prompt_id, prompt_version=prompt_version[:40],
                            prompt_source=prompt_source, engine=engine, model_name=model, model_version=model_version,
                            status=status, error_code=error_code, attempts=attempts, duration_ms=duration_ms,
                            prompt_tokens=prompt_tokens, output_tokens=output_tokens, item_count=item_count))
            s.commit()
    except Exception as exc:  # noqa: BLE001
        log.warning("could not record AI call log: %s", exc)


class BaseEngine:
    engine = "json"

    def __init__(self, llm, db=None, workspace_id=None, *, log_calls: bool = True):
        self.llm, self.db, self.workspace_id, self.log_calls = llm, db, workspace_id, log_calls

    @property
    def model(self) -> str:
        return self.llm.model

    def _log(self, **kw) -> None:
        if self.log_calls:
            case_id = self.db.info.get("case_id") if self.db is not None else None
            log_call(self.workspace_id, engine=self.engine, model=self.llm.model, case_id=case_id, **kw)

    def _call(self, *, prompt_id: str, version: str, source: str, system: str, user: str, model_cls, item_count=None,
              format_schema=None, validator=None, temperature=None) -> PromptRun:
        started = time.monotonic()
        try:
            res = self.llm.structured(system, user, model_cls, format_schema=format_schema, validator=validator, temperature=temperature)
        except LLMError as exc:
            self._log(prompt_id=prompt_id, prompt_version=version, prompt_source=source, model_version=None,
                      status=STATUS_BY_CODE.get(exc.code, "error"), error_code=exc.code,
                      attempts=getattr(exc, "attempts", 0) or 0, duration_ms=int((time.monotonic() - started) * 1000),
                      prompt_tokens=getattr(exc, "prompt_tokens", 0) or 0, output_tokens=getattr(exc, "output_tokens", 0) or 0,
                      item_count=item_count)
            raise
        run = PromptRun(data=res.data, prompt_id=prompt_id, prompt_version=version, prompt_source=source, model=res.model,
                        model_version=res.model_version, duration_ms=res.duration_ms, attempts=res.attempts,
                        prompt_tokens=getattr(res, "prompt_tokens", 0) or 0, output_tokens=getattr(res, "output_tokens", 0) or 0,
                        raw=getattr(res, "raw", None))
        self._log(prompt_id=prompt_id, prompt_version=version, prompt_source=source, model_version=res.model_version, status="ok",
                  error_code=None, attempts=run.attempts, duration_ms=run.duration_ms, prompt_tokens=run.prompt_tokens,
                  output_tokens=run.output_tokens, item_count=item_count)
        return run

    def run(self, prompt_id: str, data: dict, *, item_count: int | None = None, purpose: str | None = None,
            check: Callable[[dict], None] | None = None) -> PromptRun:
        raise NotImplementedError

    def batches(self, items: list, size: int) -> Iterator[list]:
        size = max(1, size)
        for start in range(0, len(items), size):
            yield items[start:start + size]

    def run_batched(self, prompt_id: str, items: list, size: int, make_data: Callable[[list], dict],
                    on_error: Callable[[list, LLMError], None] | None = None) -> Iterable[tuple[list, PromptRun | None]]:
        """Runs one request per batch; a failed batch yields (batch, None) after on_error, except when the model is unavailable."""
        for batch in self.batches(items, size):
            try:
                yield batch, self.run(prompt_id, make_data(batch), item_count=len(batch))
            except LLMError as exc:
                if exc.code == "llm_unavailable":
                    raise
                if on_error:
                    on_error(batch, exc)
                yield batch, None


def _with_check(validate: Callable[[object], None], check: Callable[[dict], None] | None) -> Callable[[object], None]:
    if check is None:
        return validate

    def both(obj) -> None:
        validate(obj)  # schema first: the check may rely on the documented shape
        check(obj)
    return both


class PromptManager(BaseEngine):
    engine = "json"

    def __init__(self, llm, db=None, workspace_id=None, *, log_calls: bool = True, overrides: dict[str, PromptTemplate] | None = None):
        super().__init__(llm, db, workspace_id, log_calls=log_calls)
        self.overrides = dict(overrides or {})
        self._resolved: dict[str, PromptTemplate] = {}

    def template(self, prompt_id: str) -> PromptTemplate:
        if prompt_id in self.overrides:
            return self.overrides[prompt_id]
        if prompt_id not in self._resolved:
            self._resolved[prompt_id] = active_template(self.db, self.workspace_id, prompt_id)
        return self._resolved[prompt_id]

    def run(self, prompt_id: str, data: dict, *, item_count: int | None = None, purpose: str | None = None,
            check: Callable[[dict], None] | None = None) -> PromptRun:
        """`check` validates the answer against the caller's data (raise SchemaViolation with a precise message); a
        failing answer is sent back to the model with that message, exactly like a schema error."""
        tpl = self.template(prompt_id)
        data = normalise(data)
        errs = tpl.input_errors(data)
        if errs:
            self._log(prompt_id=prompt_id, prompt_version=tpl.version, prompt_source=tpl.source, model_version=None,
                      status="input_invalid", error_code=PromptInputError.code, attempts=0, duration_ms=0, prompt_tokens=0,
                      output_tokens=0, item_count=item_count)
            raise PromptInputError(f"{prompt_id}: {'; '.join(errs[:3])}")
        system, user = tpl.render(data)
        return self._call(prompt_id=prompt_id, version=tpl.version, source=tpl.source, system=system, user=user,
                          model_cls=tpl.response_model, item_count=item_count, format_schema=tpl.output_schema,
                          validator=_with_check(tpl.validate_output, check), temperature=tpl.options.get("temperature"))


def active_template(db, workspace_id, prompt_id: str) -> PromptTemplate:
    """The workspace's active custom version if there is a valid one, else the file default."""
    default = default_prompt(prompt_id)
    if db is None or workspace_id is None:
        return default
    from app.models import PromptVersion
    row = db.scalar(select(PromptVersion).where(PromptVersion.workspace_id == workspace_id, PromptVersion.prompt_id == prompt_id,
                                                PromptVersion.is_active.is_(True)))
    if row is None:
        return default
    errs = validate_prompt_document(row.content, expected_id=prompt_id, locked_to=default.doc)
    if errs:  # e.g. the backend contract changed after the version was saved
        log.warning("active custom prompt %s %s is no longer valid, using the default: %s", prompt_id, row.version, errs[:2])
        return default
    return PromptTemplate(doc=row.content, source="custom", version_id=str(row.version_id))


def get_prompt_manager(db, workspace_id) -> BaseEngine:
    llm = get_llm(db, workspace_id)
    from app.models import AIModelSetting
    engine = db.scalar(select(AIModelSetting.prompt_engine).where(AIModelSetting.workspace_id == workspace_id))
    if engine == "legacy_text":
        from app.services.llm.legacy_engine import LegacyPromptEngine
        return LegacyPromptEngine(llm, db, workspace_id)
    return PromptManager(llm, db, workspace_id)


__all__ = ["PromptManager", "PromptRun", "PromptInputError", "get_prompt_manager", "active_template", "LLMInvalidResponse"]
