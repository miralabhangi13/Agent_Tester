"""Load a test suite from YAML and validate it, with error messages a human can act on."""

from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError
from pydantic_core import ErrorDetails

from app.core.models import Suite


class SuiteLoadError(Exception):
    """The suite file could not be read or is invalid.

    `message` is a one-line summary; `errors` lists each problem, e.g.
    "cases[0] (id: refund-policy) > checks[1]: 'contains' check needs a non-empty text 'value'".
    """

    def __init__(self, message: str, errors: list[str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.errors = errors or []

    def __str__(self) -> str:
        if not self.errors:
            return self.message
        return self.message + "\n" + "\n".join(f"  - {error}" for error in self.errors)


def load_suite(path: str | Path) -> Suite:
    """Read a suite YAML file from disk and validate it."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SuiteLoadError(f"Suite file not found: {path}") from None
    except OSError as exc:
        raise SuiteLoadError(f"Could not read suite file {path}: {exc}") from exc
    return parse_suite(text, source=str(path))


def parse_suite(text: str, source: str = "<suite>") -> Suite:
    """Parse YAML text into a validated Suite. `source` is only used in error messages."""
    # safe_load only builds plain data (dicts, lists, strings, numbers). Plain `yaml.load`
    # can create arbitrary Python objects, which is dangerous for uploaded files.
    try:
        data = yaml.safe_load(text)
    except yaml.MarkedYAMLError as exc:
        mark = exc.problem_mark
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        raise SuiteLoadError(f"{source}: invalid YAML{where}: {exc.problem or exc}") from None
    except yaml.YAMLError as exc:
        raise SuiteLoadError(f"{source}: invalid YAML: {exc}") from None

    if data is None:
        raise SuiteLoadError(f"{source}: the file is empty")
    if not isinstance(data, dict):
        raise SuiteLoadError(
            f"{source}: the top level must be a mapping with 'name' and 'cases' keys"
        )

    try:
        return Suite.model_validate(data)
    except ValidationError as exc:
        errors = [_format_error(error, data) for error in exc.errors()]
        plural = "s" if len(errors) != 1 else ""
        raise SuiteLoadError(
            f"{source}: suite is invalid ({len(errors)} problem{plural})", errors
        ) from None


def _format_error(error: ErrorDetails, data: Any) -> str:
    """Turn one Pydantic error into 'where: what is wrong'."""
    message = error["msg"].removeprefix("Value error, ")
    if error["type"] == "extra_forbidden":
        message += " (unknown field, check the spelling)"
    return f"{_format_location(error['loc'], data)}: {message}"


def _format_location(loc: tuple[int | str, ...], data: Any) -> str:
    """Make a readable path like "cases[0] (id: refund-policy) > checks[1] > value".

    We walk the original YAML data along the error location, so we can show the case id,
    which is much easier to find in a file than "case number 0".
    """
    segments: list[str] = []
    node: Any = data
    for key in loc:
        child: Any = None
        if isinstance(key, int) and isinstance(node, list) and 0 <= key < len(node):
            child = node[key]
        elif isinstance(key, str) and isinstance(node, dict):
            child = node.get(key)

        if isinstance(key, int) and segments:
            segments[-1] += f"[{key}]"
            if isinstance(child, dict) and "id" in child:
                segments[-1] += f" (id: {child['id']})"
        else:
            segments.append(str(key))
        node = child
    return " > ".join(segments) or "(top level)"
