"""pytest plugin: dump parametrize case parameters by node ID to JSON.

    DUMP_PARAMS_FILE=.test-notes/before.json PYTHONPATH=<skill>/scripts \\
        python -m pytest tests --collect-only -q -p dump_params
    diff .test-notes/before.json .test-notes/after.json

Use this to prove that refactoring a table (for example, ``pytest.param`` to a
``namedtuple`` case or moving rows into a builder) did not change the data.
Values are normalized:

- ``namedtuple`` -> dict of fields; collections are normalized recursively;
- zero-argument factory -> ``<call name>`` mapped to its normalized return
  value, or to the exception type and message if calling it raises;
- other objects -> type and ``vars()`` when ``repr`` contains a memory address.

Tests are not executed (``--collect-only``). The plugin is loaded via ``-p``
before ``conftest.py``, so it imports neither the project config nor modules.
"""

import inspect
import json
import os

DEPTH_LIMIT = 6


def normalize(value, depth=0):
    if depth > DEPTH_LIMIT:
        return f"<depth limit {type(value).__name__}>"
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, tuple) and hasattr(value, "_fields"):
        return {"<namedtuple>": type(value).__name__, **{
            field: normalize(getattr(value, field), depth + 1) for field in value._fields
        }}
    if isinstance(value, dict):
        return {str(key): normalize(item, depth + 1) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [normalize(item, depth + 1) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted((normalize(item, depth + 1) for item in value), key=repr)
    if callable(value) and not isinstance(value, type):
        name = f"<call {getattr(value, '__module__', '?')}.{getattr(value, '__qualname__', repr(value))}>"
        try:
            takes_no_arguments = not any(
                parameter.default is inspect.Parameter.empty
                and parameter.kind in (parameter.POSITIONAL_ONLY, parameter.POSITIONAL_OR_KEYWORD)
                for parameter in inspect.signature(value).parameters.values()
            )
        except (TypeError, ValueError):
            takes_no_arguments = False
        if not takes_no_arguments:
            return name
        # A negative-case factory may raise intentionally; compare exception type and text.
        try:
            return {name: normalize(value(), depth + 1)}
        except Exception as error:
            return {name: {"<raised>": f"{type(error).__name__}: {error}"}}
    text = repr(value)
    if " at 0x" in text and hasattr(value, "__dict__"):
        return {f"<{type(value).__name__}>": normalize(vars(value), depth + 1)}
    return text


def pytest_collection_finish(session):
    target = os.environ.get("DUMP_PARAMS_FILE")
    if not target:
        raise RuntimeError("dump_params: set DUMP_PARAMS_FILE to the output JSON path")
    dump = {
        item.nodeid: normalize(item.callspec.params)
        for item in session.items if hasattr(item, "callspec")
    }
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    with open(target, "w", encoding="utf-8") as file:
        json.dump(dump, file, ensure_ascii=False, indent=2, sort_keys=True)
