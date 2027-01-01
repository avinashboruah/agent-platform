"""Local validation of untrusted tool schemas/arguments, without reference resolution."""

import json
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError


def validate_tool_arguments(schema: dict[str, Any], arguments: dict[str, Any]) -> None:
    """Raise a fixed error before dispatch for oversized, unsafe or invalid arguments."""
    try:
        encoded = json.dumps(schema, allow_nan=False)
        if len(encoded) > 16_000 or any(
            f'"{key}"' in encoded for key in ("$ref", "$dynamicRef", "$recursiveRef")
        ):
            raise ValueError
        if len(json.dumps(arguments, allow_nan=False)) > 8_000:
            raise ValueError
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(arguments)
    except ValueError, TypeError, SchemaError, ValidationError, RecursionError:
        raise ValueError("Tool schema or arguments failed host validation.") from None
