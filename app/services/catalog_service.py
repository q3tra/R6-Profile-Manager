"""Lecture du catalogue, avec cache mémoire (exigence Q2).

Le catalogue ne change que par un import (CatalogImportService), qui appelle invalidate().
Les listes sont relues au plus une fois entre deux imports ; les objets renvoyés sont immuables
et chaque appel renvoie une nouvelle liste, que l'appelant peut modifier sans toucher au cache.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, TypeVar

from ..domain.models import CatalogInfo, CatalogSource, Operator, Weapon
from ..infra.db import Database
from ..repositories.catalog_repo import CatalogRepository

T = TypeVar("T")


@dataclass(frozen=True)
class CatalogEntry:
    operator: Operator
    weapons: list[Weapon]
    sources: list[CatalogSource]


@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0
    invalidations: int = 0


class CatalogService:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._cache: dict[tuple, object] = {}
        self.stats = CacheStats()

    def invalidate(self) -> None:
        self._cache.clear()
        self.stats.invalidations += 1

    def _cached(self, key: tuple, load: Callable[[CatalogRepository], T]) -> T:
        if key in self._cache:
            self.stats.hits += 1
        else:
            self.stats.misses += 1
            with self.db.connection() as conn:
                self._cache[key] = load(CatalogRepository(conn))
        value = self._cache[key]
        return list(value) if isinstance(value, list) else value

    def operators(self, side: str | None = None, include_inactive: bool = False) -> list[Operator]:
        return self._cached(("operators", side, include_inactive),
                            lambda repo: repo.list_operators(side, include_inactive))

    def weapons_for(self, operator_id: int, include_inactive: bool = False) -> list[Weapon]:
        return self._cached(("weapons_for", operator_id, include_inactive),
                            lambda repo: repo.list_weapons(operator_id, include_inactive))

    def all_weapons(self, include_inactive: bool = False) -> list[Weapon]:
        return self._cached(("all_weapons", include_inactive),
                            lambda repo: repo.list_all_weapons(include_inactive))

    def entries(self) -> list[CatalogEntry]:
        return self._cached(("entries",), lambda repo: [
            CatalogEntry(op, repo.list_weapons(op.id, include_inactive=True), repo.operator_sources(op.id))
            for op in repo.list_operators(include_inactive=True)])

    def operators_sharing(self, weapon_id: int) -> list[Operator]:
        return self._cached(("sharing", weapon_id), lambda repo: repo.operators_for_weapon(weapon_id))

    def info(self) -> CatalogInfo | None:
        return self._cached(("info",), lambda repo: repo.info())
