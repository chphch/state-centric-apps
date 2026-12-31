"""Whose turn it is to write. PostgreSQL undoes a SERIALIZABLE transaction that it cannot order among those that ran beside
it (40001), and whoever began it runs it again. That alone is no way out for each. For what was read PostgreSQL notes whole
pages, so two transactions are in each other's way although they touch different rows, when these or their entries in an index
share a page; and a long one among many short ones meets such another one every time.

So the writers of an app server run side by side (beside), and one that has been undone several times runs while no other does
(alone): it waits for those that are writing, and those that come meanwhile wait for it. PostgreSQL undoes a transaction only
for one that commits while it runs, and then there is none. Each wait ends after WAIT seconds, for a transaction may itself be
waiting for something, for the answer of a device above all.

What an agent does between its BEGIN and its COMMIT has no turn: it may take a minute."""
from __future__ import annotations

import contextlib
import threading
from typing import Callable, Iterator

WAIT = 2.0


class Turns:
    def __init__(self) -> None:
        self._changed = threading.Condition()
        self._writing = 0  # transactions that run
        self._alone = 0  # those among them that run alone, and those that wait to

    @contextlib.contextmanager
    def beside(self) -> Iterator[None]:
        with self._run(lambda: not self._alone):
            yield

    @contextlib.contextmanager
    def alone(self) -> Iterator[None]:
        with self._changed:
            self._alone += 1
        try:
            with self._run(lambda: not self._writing):
                yield
        finally:
            with self._changed:
                self._alone -= 1
                self._changed.notify_all()

    @contextlib.contextmanager
    def _run(self, may: Callable[[], bool]) -> Iterator[None]:
        with self._changed:
            self._changed.wait_for(may, WAIT)
            self._writing += 1
        try:
            yield
        finally:
            with self._changed:
                self._writing -= 1
                self._changed.notify_all()
