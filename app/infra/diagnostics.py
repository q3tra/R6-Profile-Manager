"""Profil de diagnostic (exigence Q7) : mesure des durées, désactivée par défaut.

Désactivé, measure() ne fait rien d'autre qu'un test de booléen : aucune horloge lue, rien d'enregistré.
Activé, chaque opération mesurée met à jour une statistique en mémoire (nombre, total, maximum)
et écrit une ligne « [diag] » dans le journal. Les noms d'opérations sont fixes, jamais issus des données.
"""
from __future__ import annotations

import functools
import logging
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Iterator

log = logging.getLogger("r6pm.diag")


@dataclass
class OperationStats:
    count: int = 0
    total_ms: float = 0.0
    max_ms: float = 0.0

    @property
    def mean_ms(self) -> float:
        return self.total_ms / self.count if self.count else 0.0


class Diagnostics:
    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        self.clock = clock
        self.enabled = False
        self.operations: dict[str, OperationStats] = {}

    def reset(self) -> None:
        self.operations.clear()

    def record(self, name: str, elapsed_ms: float) -> None:
        stats = self.operations.setdefault(name, OperationStats())
        stats.count += 1
        stats.total_ms += elapsed_ms
        stats.max_ms = max(stats.max_ms, elapsed_ms)
        log.info("[diag] %s : %.1f ms", name, elapsed_ms)

    @contextmanager
    def measure(self, name: str) -> Iterator[None]:
        if not self.enabled:
            yield
            return
        start = self.clock()
        try:
            yield
        finally:
            self.record(name, (self.clock() - start) * 1000)


DIAG = Diagnostics()


def measured(name: str):
    """Décorateur : mesure l'appel quand le mode diagnostic est actif."""
    def wrap(func):
        @functools.wraps(func)
        def inner(*args, **kwargs):
            with DIAG.measure(name):
                return func(*args, **kwargs)
        return inner
    return wrap


class StartupTimer:
    """Durées des phases du démarrage, toujours relevées (une fois, coût négligeable)."""

    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        self.clock = clock
        self.phases: list[tuple[str, float]] = []
        self._start = self._last = clock()
        self.started_at = self._start

    def lap(self, phase: str) -> None:
        now = self.clock()
        self.phases.append((phase, (now - self._last) * 1000))
        self._last = now

    @property
    def total_ms(self) -> float:
        return (self._last - self._start) * 1000
