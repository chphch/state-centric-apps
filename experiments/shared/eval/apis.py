"""The `apis` object an agent's code calls, shared by every app (README.md, "agent 실행").

An app's folder builds its interfaces out of these (app.py: make_apis): `apis.<app>.<function>` for an
API agent, `apis.sql.*` for a ExoApp agent, and both get `apis.supervisor.complete_task` and
`apis.api_docs`. Results print as indented JSON, as AppWorld's do.
"""

import json
from collections.abc import Callable
from typing import Any


class TaskDone(Exception):
    pass


def _json_text(value: Any) -> str:
    return json.dumps(value, indent=1, ensure_ascii=False, default=str)


class JsonList(list):
    """A list that prints as indented JSON, as AppWorld's API results do."""

    __str__ = __repr__ = _json_text


class JsonDict(dict):
    """A dict that prints as indented JSON, as AppWorld's API results do."""

    __str__ = __repr__ = _json_text


def _printable(value: Any) -> Any:
    if isinstance(value, list) and not isinstance(value, JsonList):
        return JsonList(value)
    if isinstance(value, dict) and not isinstance(value, JsonDict):
        return JsonDict(value)
    return value


class App:
    def __init__(self, name: str, functions: dict[str, Callable[..., Any]]):
        self._name = name
        self._functions = functions

    def __getattr__(self, attr: str) -> Callable[..., Any]:
        if attr.startswith("_"):
            raise AttributeError(attr)
        if attr not in self._functions:
            raise Exception(f"No API named '{attr}' found in the {self._name} app.")
        function = self._functions[attr]
        return lambda *args, **kwargs: _printable(function(*args, **kwargs))


class Apis:
    def __init__(self, apps: dict[str, App]):
        self._apps = apps

    def __getattr__(self, attr: str) -> App:
        if attr.startswith("_"):
            raise AttributeError(attr)
        if attr not in self._apps:
            raise Exception(f"No app named '{attr}' found.")
        return self._apps[attr]


class Supervisor:
    """apis.supervisor: how a run ends."""

    def __init__(self) -> None:
        self.answer: Any = None
        self.status: str | None = None
        self.done = False

    def complete_task(self, answer: Any = None, status: str = "success") -> dict[str, str]:
        self.answer, self.status, self.done = answer, status, True
        raise TaskDone()


SUPERVISOR_DOC = {
    "name": "supervisor",
    "description": "Finish the task: apis.supervisor.complete_task(answer=...) with the answer if the task asks "
    "a question, or with no answer when the task is to change something.",
}
