"""Whose turn it is to write. PostgreSQL undoes a SERIALIZABLE transaction that it cannot order among those that ran beside
it (40001), and whoever began it runs it again. That alone is no way out for each. For what was read PostgreSQL notes whole
pages, so two transactions are in each other's way although they touch different rows, when these or their entries in an index
share a page; and a long one among many short ones meets such another one every time.

So the writers of an app server run side by side (beside), and one that has been undone several times runs while no other does
(alone): it waits for those that are writing, and those that come meanwhile wait for it. PostgreSQL undoes a transaction only
for one that commits while it runs, and then there is none. Those that are to run alone do so in the order in which they came.
Each wait has an end, for a transaction may itself be waiting for something, for the answer of a device above all.

What an agent does between its BEGIN and its COMMIT has no turn: it may take a minute."""
from __future__ import annotations

import contextlib
import threading
from typing import Callable, Iterator

WAIT = 2.0  # seconds that one that is to run alone waits for those that are writing
HELD = 5.0  # seconds that others wait for it


class Turns:
    def __init__(self) -> None:
        self._changed = threading.Condition()
        self._writing = 0  # transactions that run
        self._alone: list[object] = []  # those that run alone or wait to, in their order

    def beside(self) -> contextlib.AbstractContextManager[None]:
        return self._turn((lambda: not self._alone, HELD))

    @contextlib.contextmanager
    def alone(self) -> Iterator[None]:
        me = object()
        with self._changed:
            self._alone.append(me)
        try:
            with self._turn((lambda: self._alone[0] is me, HELD), (lambda: not self._writing, WAIT)):
                yield
        finally:
            with self._changed:
                self._alone.remove(me)
                self._changed.notify_all()

    @contextlib.contextmanager
    def _turn(self, *waits: tuple[Callable[[], bool], float]) -> Iterator[None]:
        with self._changed:
            for is_so, seconds in waits:
                self._changed.wait_for(is_so, seconds)
            self._writing += 1
        try:
            yield
        finally:
            with self._changed:
                self._writing -= 1
                self._changed.notify_all()
