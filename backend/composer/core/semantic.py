"""Loads semantic_layer.yaml + language_bn.yaml into typed objects."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .dialects import Dialect

SEM_DIR = Path(__file__).resolve().parent.parent / "semantic"

# Bangla letters that exist both as one precomposed code point and as base + nukta. NFC turns the
# precomposed form into the pair, but databases often store the precomposed one, so a value map
# lists both spellings.
_PRECOMPOSED = {"ড়": "ড়", "ঢ়": "ঢ়", "য়": "য়"}
_STRIP = " \t.,।"


def map_key_variants(raw: str) -> set[str]:
    """Spellings of `raw` that a value map should match: trimmed, without trailing punctuation,
    in NFC and precomposed Bangla form, upper-cased (the SQL side compares UPPER(TRIM(col)))."""
    out: set[str] = set()
    for base in {raw.strip(), raw.strip().rstrip(_STRIP)}:
        nfc = unicodedata.normalize("NFC", base)
        pre = nfc
        for pair, single in _PRECOMPOSED.items():
            pre = pre.replace(pair, single)
        out |= {base.upper(), nfc.upper(), pre.upper()}
    return {s for s in out if s}


def _sql_lit(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


@dataclass
class ValueMap:
    """Raw stored spelling -> canonical value, loaded from a YAML file (see value_maps in semantic_layer.yaml).

    `keys` maps every spelling variant (upper-cased) to its canonical value, or to None for values
    that are known not to be valid (shown as empty). Unknown spellings pass through unchanged.
    """
    name: str
    keys: dict[str, str | None]

    @classmethod
    def load(cls, name: str, path: Path) -> "ValueMap":
        data = yaml.safe_load(open(path, encoding="utf-8")) or {}
        keys: dict[str, str | None] = {}

        def put(raw: object, canon: str | None) -> None:
            for k in map_key_variants(str(raw)):
                if k in keys and keys[k] != canon:
                    raise ValueError(f"value map {name}: {raw!r} maps to both {keys[k]!r} and {canon!r}")
                keys[k] = canon

        for canon, raws in (data.get("map") or {}).items():
            put(canon, canon)                      # the canonical spelling maps to itself
            for raw in raws or []:
                put(raw, canon)
        for raw in data.get("invalid") or []:
            if raw is not None and str(raw).strip():
                put(raw, None)
        for k, v in keys.items():
            for s in (k, v or ""):
                if any(ch in s for ch in "{}:"):   # template / bind-parameter syntax must not reach SQL
                    raise ValueError(f"value map {name}: unsupported character in {s!r}")
        return cls(name, keys)

    def sql(self, col: str) -> str:
        """CASE expression over an already-rendered column expression. Literals come only from the YAML file."""
        whens = " ".join(f"WHEN {_sql_lit(k)} THEN {_sql_lit(v) if v is not None else 'NULL'}"
                         for k, v in sorted(self.keys.items()))
        return f"(CASE UPPER(TRIM({col})) {whens} ELSE NULLIF(TRIM({col}), '') END)"


@dataclass
class Field:
    key: str
    entity: str | None
    label: str
    type: str                      # text | date | num | money | grain
    label_en: str = ""
    expr: str = ""
    synonyms: list[str] = field(default_factory=list)
    values: dict[str, list[str]] = field(default_factory=dict)
    value_labels: dict[str, str] = field(default_factory=dict)
    value_labels_en: dict[str, str] = field(default_factory=dict)
    display: str | None = None     # e.g. "country" -> use gazetteer label map
    grain: str | None = None       # year | month for pseudo fields
    # Optional filter for many-valued fields (e.g. a project's donors): a boolean SQL template where
    # `$cond` is replaced by the bound comparison ("= :p0", "IN (:p0, :p1)"). Used instead of `expr`
    # in WHERE, so filtering matches ANY related row without joining (and multiplying) them.
    filter_expr: str | None = None
    # Optional name of a value map (value_maps in semantic_layer.yaml) applied on top of `expr`.
    value_map: str | None = None
    vmap: ValueMap | None = None
    # "passport expires …": a field mentioned with an expiry phrase means this date field (e.g. expert.passport)
    expires_as: str | None = None
    # False: this field's words never pick the subject (shared sector words keep selecting entities.spend);
    # they are still understood when the subject is named ("স্বাস্থ্য খাতের প্রকল্প")
    vote: bool = True
    # list column shown instead of this field when a question filters on it (project.district -> project.districts)
    list_as: str | None = None

    def sql(self, d: Dialect) -> str:
        x = d.render(self.expr)
        return self.vmap.sql(x) if self.vmap else x

    @property
    def numeric(self) -> bool:
        return self.type in ("num", "money")


@dataclass
class Entity:
    key: str
    label: str
    unit: str
    alias: str
    pk: str
    priority: int
    synonyms: list[str]
    name_field: str
    date_field: str
    expiry_field: str
    default_columns: list[str]
    refs: dict[str, str]
    summary: list[dict]
    insights: list[dict]
    # False: words shared with other subjects ("জেলা", "বাজেট") never make this the inferred subject
    infer: bool = True
    label_en: str = ""
    unit_en: str = ""
    plural_en: str = ""
    # money field summed when the user groups without naming a measure ("খাত অনুসারে প্রকল্পের ব্যয়"); default count
    default_measure: str | None = None
    # list reports sort by date_field; True = oldest first (e.g. renewals: expired / expiring first)
    list_asc: bool = False
    # columns every list shows; other columns appear only when the question mentions them. Default [name_field]
    list_columns: list[str] = field(default_factory=list)
    # money field compared when an amount has no field word ("১০ লাখের বেশি অনুদান" -> donation.amount)
    amount_field: str | None = None


@dataclass
class Edge:
    a: str
    b: str
    on: str


@dataclass
class SemanticLayer:
    tables: dict[str, str]
    edges: list[Edge]
    entities: dict[str, Entity]
    fields: dict[str, Field]
    gazetteer: list[dict]
    lang: dict
    overview: dict = field(default_factory=dict)   # management overview sections

    @classmethod
    def load(cls, sem_path: Path | None = None, lang_path: Path | None = None) -> "SemanticLayer":
        sem = yaml.safe_load(open(sem_path or SEM_DIR / "semantic_layer.yaml", encoding="utf-8"))
        lang = yaml.safe_load(open(lang_path or SEM_DIR / "language_bn.yaml", encoding="utf-8"))
        groups = lang.get("example_groups") or []
        for g in groups:
            if not (g.get("id") and g.get("label") and g.get("label_en") and g.get("items")):
                raise ValueError(f"example_groups: each group needs id, label, label_en, items: {g.get('id')}")
        if groups:   # flat list for /api/examples, tests and the LLM's few-shot examples
            lang["examples"] = list(dict.fromkeys(i for g in groups for i in g["items"]))
        entities = {
            k: Entity(
                key=k, label=v["label"], unit=v["unit"], alias=v["alias"], pk=v["key"],
                priority=v["priority"], synonyms=v["synonyms"], name_field=v["name_field"],
                date_field=v["date_field"], expiry_field=v["expiry_field"],
                default_columns=v["default_columns"], refs=v.get("refs") or {},
                summary=v["summary"], insights=v.get("insights") or [], infer=v.get("infer", True),
                label_en=v.get("label_en") or v["label"], unit_en=v.get("unit_en") or "",
                plural_en=v.get("plural_en") or v.get("label_en") or v["label"],
                default_measure=v.get("default_measure"),
                list_asc=(v.get("list_order") or "desc") == "asc",
                list_columns=v.get("list_columns") or [v["name_field"]],
                amount_field=v.get("amount_field"),
            )
            for k, v in sem["entities"].items()
        }
        fields = {
            k: Field(
                key=k, entity=v.get("entity"), label=v["label"], label_en=v.get("label_en") or v["label"],
                type=v["type"], expr=v.get("expr", ""),
                synonyms=v.get("synonyms") or [], values=v.get("values") or {},
                value_labels=v.get("value_labels") or {}, value_labels_en=v.get("value_labels_en") or {}, display=v.get("display"), grain=v.get("grain"),
                filter_expr=v.get("filter_expr"), value_map=v.get("value_map"), expires_as=v.get("expires_as"),
                vote=v.get("vote", True), list_as=v.get("list_as"),
            )
            for k, v in sem["fields"].items()
        }
        # {field:<key>} inside a field's expr: inline that field's expression once (no nesting, no value maps),
        # so derived fields (e.g. a status computed from a cleaned date) reuse one definition.
        for fk, f in fields.items():
            for ref in re.findall(r"\{field:([\w.]+)\}", f.expr):
                src = fields.get(ref)
                if src is None or "{field:" in src.expr or src.value_map:
                    raise ValueError(f"field {fk}: {{field:{ref}}} must name a plain field without nesting or value_map")
                f.expr = f.expr.replace("{field:" + ref + "}", f"({src.expr})")
        base = (sem_path or SEM_DIR / "semantic_layer.yaml").parent
        vmaps = {name: ValueMap.load(name, base / fname) for name, fname in (sem.get("value_maps") or {}).items()}
        for fk, f in fields.items():
            if f.value_map:
                if f.value_map not in vmaps:
                    raise ValueError(f"field {fk}: unknown value_map {f.value_map}")
                f.vmap = vmaps[f.value_map]
        layer = cls(
            tables=sem["tables"],
            edges=[Edge(e["a"], e["b"], e["join_on"]) for e in sem["edges"]],
            entities=entities, fields=fields, gazetteer=sem.get("gazetteer") or [], lang=lang,
            overview=sem.get("overview") or {},
        )
        layer.validate()
        return layer

    def validate(self) -> None:
        for ek, e in self.entities.items():
            if e.alias not in self.tables:
                raise ValueError(f"entity {ek}: alias {e.alias} not in tables")
            for f in [e.name_field, e.date_field, e.expiry_field, *e.default_columns, *e.list_columns, *e.refs.values()]:
                if f not in self.fields:
                    raise ValueError(f"entity {ek}: unknown field {f}")
            if e.amount_field and (e.amount_field not in self.fields or not self.fields[e.amount_field].numeric):
                raise ValueError(f"entity {ek}: amount_field must name a numeric field")
            if e.default_measure and (e.default_measure not in self.fields or not self.fields[e.default_measure].numeric):
                raise ValueError(f"entity {ek}: default_measure {e.default_measure} must be a numeric field")
        for fk, f in self.fields.items():
            if f.type != "grain" and not f.expr:
                raise ValueError(f"field {fk}: missing expr")
            if f.entity and f.entity not in self.entities:
                raise ValueError(f"field {fk}: unknown entity {f.entity}")
            if f.list_as and (f.list_as not in self.fields or self.fields[f.list_as].filter_expr):
                raise ValueError(f"field {fk}: list_as must name a field without filter_expr")
            if f.expires_as and (f.expires_as not in self.fields or self.fields[f.expires_as].type != "date"):
                raise ValueError(f"field {fk}: expires_as must name a date field")
            if f.filter_expr is not None and f.filter_expr.count("$cond") != 1:
                raise ValueError(f"field {fk}: filter_expr must contain $cond exactly once")
        for sec in self.overview.get("sections", []):
            if sec.get("entity") not in self.entities or not sec.get("q") or not sec.get("title") or not sec.get("title_en"):
                raise ValueError(f"overview section needs entity, q, title, title_en: {sec}")
        for phrase, fk in (self.lang.get("cmp_field_hints") or {}).items():
            if fk not in self.fields:
                raise ValueError(f"cmp_field_hints: {phrase!r} -> unknown field {fk}")
        for g in self.gazetteer:
            if g["field"] not in self.fields:
                raise ValueError(f"gazetteer: unknown field {g['field']}")
        for ek, e in self.entities.items():
            templates = [s["expr"] for s in e.summary]
            for ins in e.insights:
                templates += list(ins.get("where") or []) + ([ins["select"]] if ins.get("select") else [])
            for t in templates:
                for ref in re.findall(r"\{field:([\w.]+)\}", t):
                    if ref not in self.fields:
                        raise ValueError(f"entity {ek}: unknown {{field:{ref}}} in {t!r}")
