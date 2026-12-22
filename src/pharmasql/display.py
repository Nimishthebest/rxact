"""Turn a result into what a person sees: column labels, formatted cells, and how the question was read.

What goes in:   one PartResult (query + result) and the semantic layer
What comes out: Column labels and kinds, cells as text, and (label, value) facts for "How this was worked out"
Who calls it:   the API, for the web page

Cells use the same format_value() as the answer writer, so the table on screen and the sentence above it
can never show one number in two ways (0.2188 in the table, 21.9% in the text).
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from typing import Literal

import networkx as nx
import sqlglot
from pydantic import BaseModel, Field

from pharmasql.evals import QueryResult
from pharmasql.llm.answer import _percent_columns, format_value
from pharmasql.semantic.models import Filter, Metric, SemanticLayer
from pharmasql.semantic.query import SemanticQuery

ACRONYMS = {"hcp": "HCP", "hcps": "HCPs", "id": "ID", "npi": "NPI", "pbm": "PBM", "trx": "TRx", "nrx": "NRx",
            "nbrx": "NBRx", "rx": "Rx", "ytd": "YTD", "qtd": "QTD", "mtd": "MTD", "pct": "%",
            **{f"q{n}": f"Q{n}" for n in range(1, 5)}}
CHANGE_SUFFIXES = [("_change_pct", "% change"), ("_change", "change"), ("_previous", "previous"),
                   ("_per_week", "per week")]          # longest first: _change_pct also ends the _change family
RATE_WORDS = {"share", "rate", "mix", "pct", "percent"}   # fallback columns that may hold 0-1 ratios
OPS = {"=": "is", "!=": "is not", "in": "is one of", "not in": "is not one of", "between": "is between"}


class Column(BaseModel):
    label: str
    kind: Literal["text", "date", "number", "percent"]
    measure: bool = Field(description="a measured amount (not an ID, a year or a grouping)")


class Fact(BaseModel):
    label: str
    value: str


def humanize(name: str) -> str:
    """territory_name -> Territory, hcp_id -> HCP ID, trx_change -> TRx change."""
    words = [ACRONYMS.get(w.lower(), w) for w in name.removesuffix("_name").split("_") if w]
    text = " ".join(words) or name
    return text if text[0].isupper() else text[0].upper() + text[1:]


def _metric_column(name: str, query: SemanticQuery, layer: SemanticLayer) -> str | None:
    """The label of a metric's own column or one derived from it; None when it is not a metric."""
    if name in query.metrics:
        return layer.metric(name).label or humanize(name)
    for suffix, words in CHANGE_SUFFIXES:
        base = name.removesuffix(suffix)
        if base != name and base in query.metrics:
            return f"{layer.metric(base).label or humanize(base)}, {words}"
    return None


def describe_columns(result: QueryResult, query: SemanticQuery | None, layer: SemanticLayer) -> list[Column]:
    percent = _percent_columns(query, layer) if query else set()
    out = []
    for i, name in enumerate(result.columns):
        values = [r[i] for r in result.rows if r[i] is not None]
        numeric = bool(values) and all(isinstance(v, (int, float, Decimal)) and not isinstance(v, bool) for v in values)
        if query:
            label = _metric_column(name, query, layer)
            measure = label is not None
            if name == "metric_time" and query.time and query.time.grain:
                label = query.time.grain.capitalize()
            is_percent = name in percent
        else:  # SQL written by the model: only the column name and the values to go by
            words = set(name.lower().split("_"))
            label, measure = None, numeric and not words & {"id", "year", "npi"}
            is_percent = measure and bool(words & RATE_WORDS) and all(abs(v) <= 1 for v in values)
        if numeric and measure:
            kind = "percent" if is_percent else "number"
        else:
            kind = "date" if values and all(isinstance(v, dt.date) for v in values) else "text"
        out.append(Column(label=label or humanize(name), kind=kind, measure=numeric and measure))
    return out


def show_date(d: dt.date, grain: str | None = None) -> str:
    if grain == "year":
        return str(d.year)
    if grain == "quarter":
        return f"Q{(d.month - 1) // 3 + 1} {d.year}"
    return f"{d:%b %Y}" if grain == "month" else f"{d.day} {d:%b %Y}"


def format_cells(result: QueryResult, columns: list[Column], query: SemanticQuery | None) -> list[list[str]]:
    grain = query.time.grain if query and query.time else None

    def cell(name: str, column: Column, value) -> str:
        if isinstance(value, dt.date) and not (isinstance(value, dt.datetime) and value.time() != dt.time(0)):
            return show_date(value, grain if name == "metric_time" else None)
        if isinstance(value, bool):
            return "Yes" if value else "No"
        if value is not None and column.kind == "text":
            return str(value)                      # IDs and years: 2025, never 2,025
        return format_value(value, column.kind == "percent")

    return [[cell(n, c, v) for n, c, v in zip(result.columns, columns, row)] for row in result.rows]


def pretty_sql(sql: str) -> str:
    """Model-written SQL often comes as one long line; lay it out. Unchanged if it can't be parsed."""
    try:
        return sqlglot.transpile(sql, read="duckdb", write="duckdb", pretty=True)[0]
    except (sqlglot.errors.SqlglotError, IndexError):
        return sql


def filter_words(f: Filter) -> str:
    if isinstance(f.value, bool) and f.op == "=" and f.dimension.startswith("is_"):   # is_our_brand = true
        return f"it is {'' if f.value else 'not '}{f.dimension[3:].replace('_', ' ')}"
    values = f.value if isinstance(f.value, list) else [f.value]
    joined = (" and " if f.op == "between" else ", ").join(
        ("yes" if v else "no") if isinstance(v, bool) else str(v) for v in values)
    return f"{humanize(f.dimension)} {OPS.get(f.op, f.op)} {joined}"


AGG_WORDS = {"sum": "Sum of {}", "count": "Number of rows", "count_distinct": "Number of different {}",
             "avg": "Average {}", "min": "Smallest {}", "max": "Largest {}"}


def metric_formula(metric: Metric, layer: SemanticLayer) -> str:
    """How a metric is calculated, in words, from its definition (no model involved)."""
    def name(m: str) -> str:
        return layer.metric(m).label or humanize(m)

    if metric.type == "ratio":
        return f"{name(metric.numerator)} divided by {name(metric.denominator)}"
    if metric.type == "derived":
        return re.sub(r"\b(" + "|".join(map(re.escape, metric.metrics)) + r")\b", lambda m: name(m[1]), metric.expr)
    measure = layer.measure(metric.measure)
    words = AGG_WORDS[measure.agg].format(measure.expr) + f" in {measure.table}"
    return words + "".join(f", {'and' if i else 'only where'} {filter_words(f)}" for i, f in enumerate(metric.filters))


def example_questions(layer: SemanticLayer) -> list[str]:
    """Up to four starting points built from the layer's own names, so they can be answered."""
    def label(m: Metric) -> str:
        return m.label or humanize(m.name)

    simple = [m for m in layer.metrics if m.type == "simple"]
    ratios = [m for m in layer.metrics if m.type == "ratio"]
    out = []
    if simple:
        out.append(f"What is {label(simple[0])} by month?")
        fact, graph = layer.measure(simple[0].measure).table, layer.join_graph()
        for d in layer.dimensions:                 # the first short list of groups that joins to this metric
            if d.type == "categorical" and 2 <= len(d.sample_values) <= 12 and \
                    (d.table == fact or nx.has_path(graph, fact, d.table)):
                by = humanize(d.name)
                out.append(f"What is {label(simple[0])} by {by if by[:2].isupper() else by[0].lower() + by[1:]}?")
                break
    if ratios:
        out.append(f"What is {label(ratios[0])} by month?")
    if len(simple) > 1:
        out.append(f"What was {label(simple[1])} over the last 3 months?")
    return out


def explain(query: SemanticQuery, layer: SemanticLayer) -> list[Fact]:
    """How the question was read, from the structured query itself (no model involved)."""
    facts = [Fact(label="Measure" if len(query.metrics) == 1 else "Measures",
                  value=", ".join(layer.metric(m).label or humanize(m) for m in query.metrics))]
    for m in query.metrics:
        if text := " ".join(layer.metric(m).description.split()):
            # the first sentence defines the metric; later ones are often notes for the model
            facts.append(Fact(label=f"{layer.metric(m).label or humanize(m)} means", value=text.split(". ")[0].rstrip(".")))
    if query.dimensions:
        facts.append(Fact(label="Split by", value=", ".join(humanize(d) for d in query.dimensions)))
    facts += [Fact(label="Only where", value=filter_words(f)) for f in query.filters]
    t = query.time
    if t and (t.start or t.end):
        period = f"{show_date(t.start) if t.start else 'start of the data'} to " \
                 f"{show_date(t.end) if t.end else 'end of the data'}"
    elif t and t.last_n:
        period = f"last {t.last_n} {t.last_n_unit}{'s' if t.last_n > 1 else ''} of data"
    elif t and t.period_to_date:
        period = f"{t.period_to_date.upper()}, up to the latest data"
    else:
        period = "all the data"
    facts.append(Fact(label="Period", value=period + (f", by {t.grain}" if t and t.grain else "")))
    if t and t.compare_to:
        facts.append(Fact(label="Compared with", value=t.compare_to.replace("_", " ")))
    if query.limit:
        facts.append(Fact(label="Limited to", value=f"{query.limit} rows"))
    return facts
