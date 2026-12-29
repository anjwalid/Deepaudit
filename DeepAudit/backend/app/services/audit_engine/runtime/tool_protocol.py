"""Typed function declarations and model-readable execution results."""

import asyncio
import json
import re
from abc import ABC, abstractmethod
from typing import Any, Generic, Literal, TypeVar, get_args, get_origin

from pydantic import BaseModel, ValidationError

try:
    from json_repair import repair_json
except ImportError:  # pragma: no cover
    repair_json = None

Args = TypeVar("Args", bound=BaseModel)

# Models often send the right content in a slightly different shape. Losing a finished review
# over a null field or a capital letter leaves the whole audit incomplete.
_VERDICTS = {
    "accept": "accepted", "confirm": "accepted", "confirmed": "accepted", "valid": "accepted",
    "downgrade": "downgraded", "reject": "rejected_fp", "rejected": "rejected_fp",
    "false_positive": "rejected_fp", "fp": "rejected_fp",
}
_EXPECTED = re.compile(r"'([^']*)'")


def _parsed(value: str) -> Any:
    try:
        return json.loads(value)
    except (ValueError, RecursionError):
        return None


def _repair_issue(root: dict, issue: dict, model: type[BaseModel]) -> bool:
    """Reshape one rejected value. Content is never invented: what cannot be read stays an error."""
    loc, kind = issue["loc"], issue["type"]
    if not loc:
        return False
    parent: Any = root
    for part in loc[:-1]:
        try:
            parent = parent[part]
        except (KeyError, IndexError, TypeError):
            return False
    key = loc[-1]
    if kind == "missing":
        if loc == ("artifact_type",):
            options = get_args(model.model_fields[key].annotation)
            if get_origin(model.model_fields[key].annotation) is Literal and len(options) == 1:
                root[key] = options[0]
                return True
        elif loc == ("payload",):
            inner = {k: root.pop(k) for k in list(root) if k != "artifact_type"}
            if inner:
                root["payload"] = inner
                return True
        elif key == "step" and len(loc) >= 2 and isinstance(loc[-2], int) and isinstance(parent, dict):
            # The chain is ordered: its position is its number.
            parent["step"] = loc[-2] + 1
            return True
        return False
    try:
        value = parent[key]
    except (KeyError, IndexError, TypeError):
        return False
    if kind == "extra_forbidden" or (isinstance(parent, dict) and value in (None, "")):
        if not isinstance(parent, dict):
            return False
        del parent[key]
        return True
    new = value
    if kind in {"model_type", "model_attributes_type", "dict_type", "list_type"}:
        if isinstance(value, str) and isinstance(_parsed(value), (dict, list)):
            new = _parsed(value)
        elif kind == "list_type" and isinstance(value, (str, dict)):
            new = [value]
        elif kind == "dict_type" and isinstance(value, str) and value.strip():
            new = {"note": value}
    elif kind == "literal_error" and isinstance(value, str):
        options = _EXPECTED.findall(issue.get("ctx", {}).get("expected", ""))
        word = re.sub(r"[\s-]+", "_", value.strip().lower())
        new = word if word in options else _VERDICTS.get(word) if _VERDICTS.get(word) in options else value
    elif kind == "less_than_equal" and key == "confidence" and isinstance(value, (int, float)) and value <= 100:
        new = value / 100
    elif kind == "string_type" and isinstance(value, (int, float)):
        new = str(value)
    if new is value or new == value:
        return False
    parent[key] = new
    return True


def repair_arguments(raw: Any, model: type[Args]) -> Args | None:
    """Fix the shape of a rejected call, one round of issues at a time. None when it stays invalid."""
    if isinstance(raw, str):
        data = _parsed(raw)
        if data is None and repair_json is not None:
            try:
                data = _parsed(repair_json(raw))
            except Exception:
                data = None
    else:
        data = json.loads(json.dumps(raw, default=str))
    if not isinstance(data, dict):
        return None
    for _ in range(8):
        try:
            return model.model_validate(data)
        except ValidationError as exc:
            issues = exc.errors(include_url=False)
        # A flat submission: its fields belong to the payload, they are not extra ones.
        flat = [i for i in issues if i["type"] == "missing" and i["loc"] in {("payload",), ("artifact_type",)}]
        if not any([_repair_issue(data, issue, model) for issue in flat or issues]):
            return None
    return None


class ToolExecutionResult(BaseModel):
    content: str
    is_error: bool = False
    artifact: dict | None = None
    note: str | dict | None = None
    terminal: bool = False
    outcome_unknown: bool = False

    @classmethod
    def failure(cls, code: str, message: str, **details) -> "ToolExecutionResult":
        return cls(content=json.dumps({"error": code, "message": message, **details}, ensure_ascii=False),
                   is_error=True)


def _clean_schema(schema: dict) -> None:
    # Property/definition names (including a property named "title") are user data.
    schema.pop("title", None)
    if "const" in schema:
        schema["enum"] = [schema.pop("const")]
    if isinstance(schema.get("anyOf"), list):
        non_null = [
            child
            for child in schema["anyOf"]
            if not (isinstance(child, dict) and child.get("type") == "null" and len(child) == 1)
        ]
        if len(non_null) == 1 and len(non_null) < len(schema["anyOf"]) and isinstance(non_null[0], dict):
            target = dict(non_null[0])
            schema.pop("anyOf")
            if schema.get("default") is None:
                schema.pop("default", None)
            for k, v in target.items():
                schema.setdefault(k, v)
    for key in ("properties", "$defs", "patternProperties"):
        for child in schema.get(key, {}).values():
            if isinstance(child, dict):
                _clean_schema(child)
    for key in ("items", "additionalProperties", "not"):
        if isinstance(schema.get(key), dict):
            _clean_schema(schema[key])
    for key in ("anyOf", "oneOf", "allOf", "prefixItems"):
        for child in schema.get(key, []):
            if isinstance(child, dict):
                _clean_schema(child)
    if not schema.get("$defs"):
        schema.pop("$defs", None)


class ToolSpec(Generic[Args]):
    name: str
    description: str
    args_model: type[Args]
    read_only: bool = True
    timeout_seconds: float = 60.0

    def set_timeout(self, seconds: float) -> None:
        # A specialized tool may have a tighter ceiling than the task default.
        ceiling = type(self).timeout_seconds
        self.timeout_seconds = seconds if ceiling == ToolSpec.timeout_seconds else min(seconds, ceiling)

    def to_openai_schema(self) -> dict:
        parameters = self.args_model.model_json_schema()
        _clean_schema(parameters)
        return {"type": "function", "function": {
            "name": self.name, "description": self.description, "parameters": parameters,
        }}


class BaseAuditTool(ToolSpec[Args], ABC):
    @abstractmethod
    async def execute(self, args: Args) -> ToolExecutionResult:
        """Execute a validated call using this task's injected dependencies."""

    async def run(self, raw_args: dict | str) -> ToolExecutionResult:
        try:
            if isinstance(raw_args, str):
                args = self.args_model.model_validate_json(raw_args)
            else:
                args = self.args_model.model_validate(raw_args)
        except ValidationError as exc:
            repaired_args = repair_arguments(raw_args, self.args_model)
            if repaired_args is not None:
                args = repaired_args
            else:
                issues = [{"field": ".".join(map(str, issue["loc"])), "message": issue["msg"]}
                          for issue in exc.errors(include_url=False, include_input=False)]
                return ToolExecutionResult.failure(
                    "invalid_arguments",
                    "Correct the arguments according to issues and do not repeat the same invalid call.",
                    tool=self.name,
                    issues=issues,
                )
        try:
            async with asyncio.timeout(self.timeout_seconds):
                return await self.execute(args)
        except TimeoutError:
            result = ToolExecutionResult.failure("timeout", f"{self.name} exceeded its time limit.")
        except Exception as exc:
            result = ToolExecutionResult.failure("tool_error", str(exc), tool=self.name)
        result.outcome_unknown = True
        return result
