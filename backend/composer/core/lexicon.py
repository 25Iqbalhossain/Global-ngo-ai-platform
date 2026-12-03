"""Phrase lexicon: normalised phrase -> list of meanings (Entry).

Built from three sources:
  1. semantic layer (entity words, field words, enumerated values)
  2. language file (function words: অনুসারে, কতজন, বাদে, ...)
  3. database gazetteer (division/district names, countries, NGO names, ...)
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Callable, Iterable

from .semantic import SemanticLayer
from .text import normalize

log = logging.getLogger(__name__)
FUZZY_KEY_RE = re.compile(r"^[a-z][a-z'\-]{4,}$")


@dataclass(frozen=True)
class Entry:
    k: str                     # entity|field|value|group|agg|top|most|cmp|neg|conj|list|stop
    ent: str | None = None
    f: str | None = None
    v: str | None = None
    label: str | None = None
    fn: str | None = None      # agg function
    dir: str | None = None     # group direction: prev|next
    op: str | None = None      # cmp operator


class Lexicon:
    def __init__(self) -> None:
        self.map: dict[str, list[Entry]] = {}
        self.ascii_keys: list[str] = []
        self.labels: dict[str, dict[str, str]] = {}   # label_map name -> {stored value: label}
        self.labels_en: dict[str, dict[str, str]] = {}  # field key -> {stored value: English label}

    def add(self, phrase: object, entry: Entry) -> None:
        if phrase is None:
            return
        k = normalize(str(phrase))
        if not k:
            return
        bucket = self.map.setdefault(k, [])
        if not bucket and FUZZY_KEY_RE.match(k):
            self.ascii_keys.append(k)
        if entry not in bucket:
            bucket.append(entry)

    def __contains__(self, k: str) -> bool:
        return k in self.map

    def __len__(self) -> int:
        return len(self.map)

    @classmethod
    def build(cls, sem: SemanticLayer, query: Callable[[str], Iterable[tuple]] | None = None) -> "Lexicon":
        lx = cls()
        L = sem.lang
        W = L["words"]
        for ek, e in sem.entities.items():
            for s in e.synonyms:
                lx.add(s, Entry("entity", ent=ek))
        for fk, f in sem.fields.items():
            for s in f.synonyms:
                lx.add(s, Entry("field", f=fk))
            for v, syns in f.values.items():
                for s in syns:
                    lx.add(s, Entry("value", f=fk, v=v, label=f.value_labels.get(v, v)))
        for w in W["group_prev"]:
            lx.add(w, Entry("group", dir="prev"))
        for w in W["group_next"]:
            lx.add(w, Entry("group", dir="next"))
        for fn, words in W["agg"].items():
            for w in words:
                lx.add(w, Entry("agg", fn=fn))
        for kind in ("top", "most", "neg", "conj", "list", "stop", "overview"):
            for w in W.get(kind, []):
                lx.add(w, Entry(kind))
        for w in W["gt"]:
            lx.add(w, Entry("cmp", op=">"))
        for w in W["lt"]:
            lx.add(w, Entry("cmp", op="<"))

        if query is not None:
            lx._load_gazetteer(sem, query)
        log.info("lexicon built: %d phrases", len(lx))
        return lx

    def _load_gazetteer(self, sem: SemanticLayer, query: Callable[[str], Iterable[tuple]]) -> None:
        aliases = sem.lang.get("aliases") or {}
        for g in sem.gazetteer:
            try:
                rows = list(query(g["sql"]))
            except Exception as exc:  # a missing table must not take the API down
                log.warning("gazetteer %s failed: %s", g["field"], exc)
                continue
            extra = aliases.get(g.get("alias_key"), {}) if g.get("alias_key") else {}
            label_map = self.labels.setdefault(g["label_map"], {}) if g.get("label_map") else None
            en_map = self.labels_en.setdefault(g["field"], {}) if g.get("label_col_en") is not None else None
            seen_values = set()
            for row in rows:
                value = row[g["value_col"]]
                if value is None:
                    continue
                label = row[g["label_col"]] or value
                if label_map is not None:
                    label_map[value] = label
                if en_map is not None:
                    en_map[value] = row[g["label_col_en"]] or value
                seen_values.add(value)
                entry = Entry("value", f=g["field"], v=value, label=label)
                for c in g["synonym_cols"]:
                    syn = row[c]
                    if syn:
                        self.add(syn, entry)
                        self.add(str(syn).replace("'", ""), entry)
                for syn in extra.get(value, []):
                    self.add(syn, entry)
            # aliases for values the DB doesn't list under the same spelling (e.g. Bangla designations)
            for value, syns in extra.items():
                if value not in seen_values and g.get("alias_key") == "position":
                    for syn in syns:
                        self.add(syn, Entry("value", f=g["field"], v=value, label=value))
