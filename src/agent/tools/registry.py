"""Tool specs and the descriptions file. Public API: `Args`, `ToolSpec`, `load_descriptions`, `build_specs`.

The sentences the model reads live in `prompts/agent/tools-<version>.json`, not in a tool module.
"""

import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

_PROMPTS = Path(__file__).resolve().parents[3] / "prompts" / "agent"
_VERSION = re.compile(r"[A-Za-z0-9._-]+")


class Args(BaseModel):
    """Base for argument models. Unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid")


class ToolSpec(BaseModel):
    """One tool the model may call. `result_model` is the success shape; checking it comes later."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    name: str
    args_model: Any
    result_model: Any
    safe: bool
    side_effect: bool

    @field_validator("args_model", "result_model")
    @classmethod
    def model_class(cls, value: object) -> type[BaseModel]:
        if not isinstance(value, type) or not issubclass(value, BaseModel):
            raise ValueError("expected a pydantic model")
        return value


def load_descriptions(version: str, directory: Path | None = None) -> dict[str, Any]:
    """Load `tools-<version>.json`. A missing file or a missing description/params field raises ValueError."""
    if not _VERSION.fullmatch(version):
        raise ValueError(f"unknown descriptions version {version!r}")
    path = (directory or _PROMPTS) / f"tools-{version}.json"
    if not path.is_file():
        raise ValueError(f"tool descriptions not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"tool descriptions are not valid JSON: {path}") from exc
    if not isinstance(data, dict):
        raise ValueError("tool descriptions must be a JSON object")
    for name, item in data.items():
        if not isinstance(item, dict) or "description" not in item or "params" not in item:
            raise ValueError(f"{name}: description file is missing description or params")
        if not isinstance(item["params"], dict):
            raise ValueError(f"{name}: params must be an object")
    return data


def build_specs(tools: list[ToolSpec], descriptions: dict[str, Any]) -> list[dict[str, Any]]:
    """OpenAI function specs. Parameter texts come from `descriptions`. Titles are removed."""
    specs: list[dict[str, Any]] = []
    for tool in tools:
        entry = descriptions.get(tool.name)
        if not isinstance(entry, dict) or "description" not in entry:
            raise ValueError(f"missing description for {tool.name}")
        params = entry.get("params")
        if not isinstance(params, dict):
            raise ValueError(f"{tool.name}: description file is missing params")
        schema = _strip_titles(tool.args_model.model_json_schema())
        schema.pop("$schema", None)
        schema["additionalProperties"] = False
        for field_name, prop in schema.get("properties", {}).items():
            text = params.get(field_name)
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"{tool.name}: missing description for parameter {field_name}")
            if isinstance(prop, dict):
                prop["description"] = text
        specs.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": entry["description"],
                    "parameters": schema,
                },
            }
        )
    return specs


def _strip_titles(node: Any) -> Any:
    if isinstance(node, dict):
        return {key: _strip_titles(value) for key, value in node.items() if key != "title"}
    if isinstance(node, list):
        return [_strip_titles(item) for item in node]
    return node
