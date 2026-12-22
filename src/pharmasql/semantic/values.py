"""Value index: which values really exist in each text dimension, read from the DATA.

What goes in:   a DuckDB connection with the dataset loaded, and its SemanticLayer
What comes out: a ValueIndex (every distinct value + row count, per categorical dimension),
                which can
                  - resolve a value from a question to the exact spelling in the data
                    ("glucavex" -> "Glucavex", an approved alias -> its canonical value)
                  - say "not found, did you mean ...?" for values that don't exist
                  - list short value sets for the LLM prompt (drugs, regions, channels)
                  - find likely spelling variants IN THE DATA, for a person to approve
Who calls it:   built once when a dataset is loaded (cheap: one GROUP BY per dimension);
                used on every question by compile_query(..., values=index)

Why not just the YAML's sample_values? They are typed by a person and go stale: if next month's
file adds a fifth drug, the YAML still lists four. The index always matches the loaded data.

Spelling variants in the data are DETECTED here, never fixed here. The data stays as loaded;
a person approves groupings, which are saved as value_aliases in the semantic layer.
  - case_or_space: values equal after lower-casing and collapsing spaces ("GLUCAVEX", "Glucavex ")
                   -> safe, suggested with confidence "auto"
  - spelling:      a small typo within a word ("Glucavx", "Retial") -> suggested with confidence
                   "review", because similar names are often genuinely different ("Northeast - NY"
                   vs "Northeast - NJ", "Territory 1" vs "Territory 11"), so those are excluded.
"""

from __future__ import annotations

import difflib
import re
from typing import Literal

import duckdb
from pydantic import BaseModel

from .issues import Issue
from .models import Dimension, SemanticLayer
from .query import SemanticQuery

MAX_DISTINCT = 100_000      # above this a column is not indexed (free text, not a dimension)
PROMPT_MAX_VALUES = 50      # dimensions with up to this many values are listed in full for the LLM
SPELLING_MAX_VALUES = 500   # pairwise typo check only on dimensions this small (it is O(n^2))
SHORT_WORD = 4              # words this short (NY/NJ, A/B, Cash/Case): any difference there is real


class ValueCount(BaseModel):
    value: str
    rows: int


class DimensionValues(BaseModel):
    dimension: str
    table: str
    distinct: int
    values: list[ValueCount]  # most rows first
    truncated: bool = False   # more than MAX_DISTINCT values: only the most common are kept


class VariantGroup(BaseModel):
    dimension: str
    canonical: str
    variants: list[str]
    rows: dict[str, int]
    kind: Literal["case_or_space", "spelling"]
    confidence: Literal["auto", "review"]

    def describe(self) -> str:
        counts = ", ".join(f"'{v}' ({self.rows[v]:,} rows)" for v in self.variants)
        return f"{self.dimension}: {counts} look like '{self.canonical}' ({self.rows[self.canonical]:,} rows) [{self.kind}]"


def _norm(value: str) -> str:
    return " ".join(value.split()).casefold()


def _tokens(value: str) -> list[str]:
    return re.findall(r"[0-9a-z]+", value.casefold())


def edit_distance(a: str, b: str) -> int:
    """Letters inserted, deleted, replaced or swapped with a neighbour ('Retial' -> 'Retail' = 1)."""
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[-1]


def _allowed_typos(length: int) -> int:
    return 0 if length <= SHORT_WORD else 1 if length < 10 else 2


def _could_be_typo(a: str, b: str) -> bool:
    """Close enough to be one value misspelled, and not two genuinely different values.

    Compared word by word, so a typo must be small RELATIVE TO THE WORD it is in:
      'Retial' / 'Retail', 'Glucavx' / 'Glucavex', 'In-Person' / 'In Person'  -> True
      'Northeast - NY' / 'Northeast - NJ'  (short code words differ)          -> False
      'Southeast' / 'Northeast'            (2 changes in a 9-letter word)      -> False
      'Territory 1' / 'Territory 11'       (numbers differ)                    -> False
    """
    ta, tb = _tokens(a), _tokens(b)
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return False
    if ta == tb:
        return True  # differ only in punctuation
    if len(ta) == len(tb):
        for x, y in zip(ta, tb):
            if x != y and edit_distance(x, y) > _allowed_typos(max(len(x), len(y))):
                return False
        return True
    ja, jb = "".join(ta), "".join(tb)  # 'MailOrder' vs 'Mail Order'
    return edit_distance(ja, jb) <= _allowed_typos(max(len(ja), len(jb)))


class ValueIndex(BaseModel):
    dimensions: dict[str, DimensionValues]
    aliases: dict[str, dict[str, str]] = {}  # dimension -> {raw variant: canonical}, from the layer
    columns: dict[str, list[str]] = {}       # table -> every column loaded, also those no metric uses

    # ---- lookups used on every question ----------------------------------------------------
    def values(self, dimension: str) -> list[str]:
        return [v.value for v in self.dimensions[dimension].values]

    def resolve(self, dimension: str, value: str) -> str | None:
        """The exact value to filter on, or None if it does not exist in the data.
        Exact match > approved alias > same value ignoring case and spacing."""
        entry = self.dimensions[dimension]
        aliases = self.aliases.get(dimension, {})
        known = {v.value for v in entry.values}
        canonicals = set(aliases.values())
        if value in known or value in canonicals:
            return aliases.get(value, value)
        by_norm = {_norm(v): v for v in [*sorted(known), *sorted(canonicals)]}
        hit = by_norm.get(_norm(value))
        return None if hit is None else aliases.get(hit, hit)

    def suggest(self, dimension: str, value: str, n: int = 3) -> list[str]:
        options = sorted({self.aliases.get(dimension, {}).get(v, v) for v in self.values(dimension)})
        by_norm = {_norm(o): o for o in options}
        return [by_norm[m] for m in difflib.get_close_matches(_norm(value), list(by_norm), n=n, cutoff=0.6)]

    # ---- text for the LLM prompt -----------------------------------------------------------
    def describe_for_prompt(self, max_values: int = PROMPT_MAX_VALUES) -> str:
        lines = []
        for name, entry in self.dimensions.items():
            aliases = self.aliases.get(name, {})
            shown = sorted({aliases.get(v.value, v.value) for v in entry.values})
            if len(shown) <= max_values:
                lines.append(f"{name}: {', '.join(shown)}")
            else:
                examples = ", ".join(aliases.get(v.value, v.value) for v in entry.values[:5])
                lines.append(f"{name}: {entry.distinct:,} values (checked on lookup), e.g. {examples}")
        return "\n".join(lines)

    def describe_columns(self) -> str:
        return "\n".join(f"- {table}: {', '.join(names)}" for table, names in self.columns.items())

    # ---- data quality: spelling variants in the data ---------------------------------------
    def variant_groups(self) -> list[VariantGroup]:
        groups: list[VariantGroup] = []
        for name, entry in self.dimensions.items():
            approved = self.aliases.get(name, {})
            rows = {v.value: v.rows for v in entry.values if v.value not in approved}

            # 1. same after case / spacing -> one group per normalised key
            by_key: dict[str, list[str]] = {}
            for v in rows:
                by_key.setdefault(_norm(v), []).append(v)
            reps = {}
            for members in by_key.values():
                best = max(members, key=lambda v: (rows[v], v == v.strip(), not v.isupper()))
                reps[best] = sum(rows[m] for m in members)
                if len(members) > 1:
                    groups.append(VariantGroup(
                        dimension=name, canonical=best, variants=[m for m in members if m != best],
                        rows={m: rows[m] for m in members}, kind="case_or_space", confidence="auto"))

            # 2. near-identical spellings -> suggest the smaller one belongs to the bigger one
            if len(reps) > SPELLING_MAX_VALUES:
                continue
            ordered = sorted(reps, key=lambda v: -reps[v])
            claimed: set[str] = set()
            for i, big in enumerate(ordered):
                if big in claimed:
                    continue
                small = [s for s in ordered[i + 1:] if s not in claimed and _could_be_typo(big, s)]
                if small:
                    claimed.update(small)
                    groups.append(VariantGroup(
                        dimension=name, canonical=big, variants=small,
                        rows={big: reps[big], **{s: reps[s] for s in small}},
                        kind="spelling", confidence="review"))
        return groups

    def report(self) -> str:
        groups = self.variant_groups()
        if not groups:
            return "No spelling variants found in the data."
        return "\n".join(f"[{g.confidence}] {g.describe()}" for g in groups)


def suggested_aliases(groups: list[VariantGroup]) -> dict[str, dict[str, list[str]]]:
    """VariantGroups -> {dimension: {canonical: [variants]}}, ready to paste into the layer YAML
    (after a person has checked the 'review' ones)."""
    out: dict[str, dict[str, list[str]]] = {}
    for g in groups:
        out.setdefault(g.dimension, {}).setdefault(g.canonical, []).extend(g.variants)
    return out


def _value_sql(dim: Dimension) -> str:
    return '"' + dim.column.replace('"', '""') + '"' if dim.column else f"({dim.expr})"


def build_value_index(con: duckdb.DuckDBPyConnection, layer: SemanticLayer,
                      max_distinct: int = MAX_DISTINCT) -> ValueIndex:
    """One GROUP BY per categorical dimension. Values are read exactly as stored."""
    dims: dict[str, DimensionValues] = {}
    for d in layer.dimensions:
        if d.type != "categorical":
            continue
        expr = _value_sql(d)
        rows = con.execute(
            f'SELECT CAST({expr} AS VARCHAR) AS v, COUNT(*) AS n FROM "{d.table}" '
            f"WHERE {expr} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT {max_distinct + 1}").fetchall()
        dims[d.name] = DimensionValues(
            dimension=d.name, table=d.table, distinct=min(len(rows), max_distinct),
            values=[ValueCount(value=v, rows=n) for v, n in rows[:max_distinct]],
            truncated=len(rows) > max_distinct)
    aliases = {d.name: d.alias_map() for d in layer.dimensions if d.value_aliases}
    columns: dict[str, list[str]] = {}
    for table, column in con.execute("SELECT table_name, column_name FROM information_schema.columns "
                                     "ORDER BY table_name, ordinal_position").fetchall():
        columns.setdefault(table, []).append(column)
    return ValueIndex(dimensions=dims, aliases=aliases, columns=columns)


def resolve_query_values(query: SemanticQuery, index: ValueIndex) -> tuple[SemanticQuery, list[Issue]]:
    """Replace filter values with their exact spelling in the data. Returns (query, issues);
    issues say what was not found and suggest close matches, so the LLM can retry."""
    errors: list[Issue] = []
    filters = []
    for f in query.filters:
        if f.dimension not in index.dimensions or f.op not in ("=", "!=", "in", "not in") or f.value is None:
            filters.append(f)
            continue
        entry = index.dimensions[f.dimension]
        values = f.value if isinstance(f.value, list) else [f.value]
        resolved = []
        for v in values:
            hit = index.resolve(f.dimension, str(v))
            if hit is not None:
                resolved.append(hit)
            elif entry.truncated:
                resolved.append(v)  # index is incomplete for this column: let the database decide
            else:
                did_you_mean = index.suggest(f.dimension, str(v))
                known = index.values(f.dimension) if entry.distinct <= PROMPT_MAX_VALUES else []
                hint = (f" Did you mean: {', '.join(did_you_mean)}?" if did_you_mean else
                        f" Known values: {known}" if known else "")
                errors.append(Issue(code="unknown_value", message=f"value '{v}' does not exist in '{f.dimension}'.{hint}",
                                    dimension=f.dimension, value=str(v), suggestions=did_you_mean,
                                    known_values=known))
        filters.append(f.model_copy(update={"value": resolved if isinstance(f.value, list) else resolved[0]
                                            if resolved else f.value}))
    return query.model_copy(update={"filters": filters}), errors
