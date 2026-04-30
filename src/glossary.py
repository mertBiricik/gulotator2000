"""Persistent cumulative glossary for translation consistency."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Iterable, List

import yaml

from .schema import GlossaryEntry


class Glossary:
    def __init__(self, terms: Dict[str, str]) -> None:
        self._terms: Dict[str, str] = dict(terms)

    @classmethod
    def load(cls, path: Path) -> "Glossary":
        if not path.exists():
            return cls({})
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        items = raw.get("terms") or []
        terms: Dict[str, str] = {}
        for item in items:
            if not isinstance(item, dict):
                continue
            en = (item.get("en") or "").strip()
            tr = (item.get("tr") or "").strip()
            if en and tr:
                terms[en] = tr
        return cls(terms)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        items = [{"en": en, "tr": tr} for en, tr in sorted(self._terms.items())]
        with open(path, "w", encoding="utf-8") as f:
            yaml.safe_dump({"terms": items}, f, allow_unicode=True, sort_keys=False)

    def add_many(self, entries: Iterable[GlossaryEntry]) -> int:
        added = 0
        for e in entries:
            en = (e.en or "").strip()
            tr = (e.tr or "").strip()
            if not en or not tr:
                continue
            if en in self._terms:
                continue
            self._terms[en] = tr
            added += 1
        return added

    def as_entries(self) -> List[GlossaryEntry]:
        return [GlossaryEntry(en=k, tr=v) for k, v in self._terms.items()]

    def __len__(self) -> int:
        return len(self._terms)
