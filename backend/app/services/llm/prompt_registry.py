"""Loading, validation and rendering of the structured JSON prompts in backend/prompts/.

A prompt document is valid when:
  * it satisfies prompts/_meta/prompt.schema.json,
  * its input_schema and output_schema are valid JSON Schema (draft 2020-12),
  * its prompt_id has a registered response contract and its output_schema equals that contract
    (descriptions may differ: they are editable wording),
  * every example's input validates against input_schema and every output against output_schema
    and the Pydantic contract.
Custom versions saved from the UI must additionally keep the file default's input_schema and
output_schema unchanged: the schemas are the backend's contract, so they are view-only.
"""
from __future__ import annotations

import copy
import json
import logging
import os
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import BaseModel, ValidationError

from app.services.llm.client import SchemaViolation
from app.services.llm.schemas import RESPONSE_MODELS, contract_schema

log = logging.getLogger(__name__)

PROMPTS_DIR = Path(os.environ.get("PROMPTS_DIR") or Path(__file__).resolve().parents[3] / "prompts")
# Keys sent to the model. title/description/changelog/input_schema are documentation; examples are filtered.
MODEL_KEYS = ("prompt_id", "version", "role", "objective", "context", "instructions", "validation_rules")


class PromptDocumentError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors[:5]))
        self.errors = errors


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


_meta_cache: dict = {}


def meta_schema() -> dict:
    if "schema" not in _meta_cache:
        _meta_cache["schema"] = _read_json(PROMPTS_DIR / "_meta" / "prompt.schema.json")
        _meta_cache["policy"] = _read_json(PROMPTS_DIR / "_meta" / "policy.json")
    return _meta_cache["schema"]


def policy() -> dict:
    meta_schema()
    return _meta_cache["policy"]


def _strip_descriptions(node):
    if isinstance(node, dict):
        return {k: _strip_descriptions(v) for k, v in node.items() if k != "description"}
    if isinstance(node, list):
        return [_strip_descriptions(v) for v in node]
    return node


def _schema_errors(errors_iter, prefix: str, limit: int = 20) -> list[str]:
    out = []
    for e in sorted(errors_iter, key=lambda e: list(e.absolute_path)):
        path = "/".join(str(p) for p in e.absolute_path)
        out.append(f"{prefix}{'/' + path if path else ''}: {e.message[:300]}")
        if len(out) >= limit:
            break
    return out


def validate_prompt_document(doc, *, expected_id: str | None = None, locked_to: dict | None = None) -> list[str]:
    """Returns a list of human-readable errors (empty = valid)."""
    if not isinstance(doc, dict):
        return ["Prompt must be a JSON object"]
    errors = _schema_errors(Draft202012Validator(meta_schema()).iter_errors(doc), "prompt")
    if errors:
        return errors
    pid = doc["prompt_id"]
    if expected_id and pid != expected_id:
        errors.append(f"prompt_id '{pid}' does not match '{expected_id}'")
    if pid not in RESPONSE_MODELS:
        return errors + [f"prompt_id '{pid}' has no response contract in the backend"]
    for key in ("input_schema", "output_schema"):
        try:
            Draft202012Validator.check_schema(doc[key])
        except SchemaError as exc:
            errors.append(f"{key} is not a valid JSON Schema: {exc.message[:300]}")
    if errors:
        return errors
    if _strip_descriptions(doc["output_schema"]) != _strip_descriptions(contract_schema(pid)):
        errors.append("output_schema does not match the backend response contract for this prompt "
                      "(run scripts/sync_prompt_schemas.py after changing app/services/llm/schemas.py)")
    if locked_to is not None:
        for key in ("input_schema", "output_schema"):
            if _strip_descriptions(doc[key]) != _strip_descriptions(locked_to[key]):
                errors.append(f"{key} cannot be changed from the UI: it is the backend contract for this prompt")
    in_v, out_v = Draft202012Validator(doc["input_schema"]), Draft202012Validator(doc["output_schema"])
    model = RESPONSE_MODELS[pid]
    for i, ex in enumerate(doc["examples"]):
        errors += _schema_errors(in_v.iter_errors(ex["input"]), f"examples/{i}/input", 5)
        out_errs = _schema_errors(out_v.iter_errors(ex["output"]), f"examples/{i}/output", 5)
        errors += out_errs
        if not out_errs:
            try:
                model.model_validate(ex["output"])
            except ValidationError as exc:
                errors.append(f"examples/{i}/output does not satisfy the backend contract: {str(exc)[:300]}")
    return errors


@dataclass
class PromptTemplate:
    doc: dict
    source: str  # file | custom | draft
    version_id: str | None = None
    _cache: dict = field(default_factory=dict, repr=False)

    @property
    def prompt_id(self) -> str:
        return self.doc["prompt_id"]

    @property
    def version(self) -> str:
        return self.doc["version"]

    @property
    def tag(self) -> str:
        return f"{self.prompt_id}@{self.version}"

    @property
    def response_model(self) -> type[BaseModel]:
        return RESPONSE_MODELS[self.prompt_id]

    @property
    def output_schema(self) -> dict:
        return self.doc["output_schema"]

    @property
    def options(self) -> dict:
        return self.doc.get("prompt_options") or {}

    @cached_property
    def _in_validator(self) -> Draft202012Validator:
        return Draft202012Validator(self.doc["input_schema"])

    @cached_property
    def _out_validator(self) -> Draft202012Validator:
        return Draft202012Validator(self.doc["output_schema"])

    def input_errors(self, data: dict) -> list[str]:
        return _schema_errors(self._in_validator.iter_errors(data), "input", 10)

    def validate_output(self, obj) -> None:
        errs = _schema_errors(self._out_validator.iter_errors(obj), "output", 10)
        if errs:
            raise SchemaViolation("JSON Schema validation failed: " + "; ".join(errs))

    @cached_property
    def system_message(self) -> str:
        d = self.doc
        msg = {k: d[k] for k in MODEL_KEYS}
        msg["error_handling"] = {k: v for k, v in d["error_handling"].items() if k != "backend_on_failure"}
        msg.update({k: v for k, v in policy().items() if k != "description"})
        shots = [{"input": e["input"], "output": e["output"]} for e in d["examples"] if e.get("include_in_prompt")]
        if shots:
            msg["examples"] = shots
        if self.options.get("include_output_schema"):
            msg["output_schema"] = d["output_schema"]
        return json.dumps(msg, ensure_ascii=False, separators=(",", ":"))

    def render(self, data: dict) -> tuple[str, str]:
        """(system, user). Injected data only ever appears inside the user message's "input" value, JSON-encoded."""
        user = json.dumps({"task": self.prompt_id, "input": data}, ensure_ascii=False, separators=(",", ":"))
        return self.system_message, user


_defaults: dict = {"sig": None, "prompts": {}}


def _signature() -> tuple:
    return tuple(sorted((p.name, p.stat().st_mtime_ns) for p in PROMPTS_DIR.glob("*.json")))


def load_defaults() -> dict[str, PromptTemplate]:
    """File defaults, validated. Reloaded when a file changes. Raises if any file is invalid (fail fast)."""
    sig = _signature()
    if sig != _defaults["sig"]:
        prompts: dict[str, PromptTemplate] = {}
        problems = []
        for path in sorted(PROMPTS_DIR.glob("*.json")):
            doc = _read_json(path)
            errs = validate_prompt_document(doc, expected_id=path.stem)
            if errs:
                problems.append(f"{path.name}: {'; '.join(errs[:3])}")
                continue
            prompts[doc["prompt_id"]] = PromptTemplate(doc=doc, source="file")
        missing = set(RESPONSE_MODELS) - set(prompts)
        if problems or missing:
            raise PromptDocumentError(problems + [f"missing prompt file for '{m}'" for m in sorted(missing)])
        _defaults.update(sig=sig, prompts=prompts)
    return _defaults["prompts"]


def default_prompt(prompt_id: str) -> PromptTemplate:
    try:
        return load_defaults()[prompt_id]
    except KeyError:
        raise KeyError(f"Unknown prompt '{prompt_id}'") from None


def copy_doc(doc: dict) -> dict:
    return copy.deepcopy(doc)
