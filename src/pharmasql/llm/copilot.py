"""Semantic layer copilot: an LLM (Sonnet) drafts the YAML for a new dataset; a person reviews it.

What goes in:   a HARDENED DuckDB connection with the dataset loaded, its DatasetProfile (profiler.py),
                optionally the LoadReport (source files and original column names) and notes from the
                person ("our brand is X", "this is the oncology market")
What comes out: a DraftResult: the draft YAML, the open questions the person must answer, what was
                left out and why, and the problems / warnings found when checking it against the data
Who calls it:   scripts/draft_layer.py, and uploads.py for files uploaded on the web page

Division of labour (the point of this file):
- CODE profiles the data (column roles, value samples, join candidates by value containment) and
  checks every draft against the data: tables/columns exist, expressions run, joins are many-to-one,
  every metric compiles and runs. Problems go back to the model, up to max_attempts.
- THE MODEL drafts meanings: readable names, code translations, measures, standard metrics, and
  marks where the data cannot tell it the business rule (which statuses count, what "current" means).
- A PERSON decides: the draft is never used until someone has answered the open questions, edited
  the YAML and saved it as semantic_layers/<name>.yaml. The copilot never writes that file.

What the model sees: column statistics and up to 10 frequent values of short columns (from the
profiler), never data rows. Expressions it writes are checked by sqlglot (one SELECT, nothing else)
and only run on a hardened connection.
"""

from __future__ import annotations

from collections.abc import Callable

import duckdb
import networkx as nx
import yaml
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field, ValidationError

from pharmasql.compiler import compile_query
from pharmasql.evals.compare import check_read_only
from pharmasql.guardrails import is_hardened
from pharmasql.ingest.excel import LoadReport
from pharmasql.ingest.profiler import DatasetProfile
from pharmasql.semantic import SemanticLayer, SemanticQuery, validate_layer_against_db

INSTRUCTIONS = """\
You draft a semantic layer (YAML) for a dataset. A person reviews your draft before it is used.

The layer is what a text-to-SQL system reads. Business users ask questions in plain words, a planner
picks metrics and dimensions from this layer, and a compiler turns them into SQL. Nobody sees raw
columns, so the layer decides what can be asked and what every number means.

You get a profile of each table (column types, a role guessed by code, null %, distinct counts,
min/max, the most frequent values of short columns), join candidates found by comparing values,
and optional notes from the person.

## Your job
1. Tables. Fact tables hold events or volumes over time: give them time_column and time_grain (the
   finest grain of that column: day, week, month...), and a grain or primary_key. Dimension tables
   hold one row per entity: give them a primary_key. Leave out tables that only repeat another table
   or cannot be queried as they are (for example a wide copy with one column per month), and say why
   in left_out.
2. Joins. Keep the join candidates that make business sense (left = many side, right = the unique
   side). Do not invent joins the candidates do not support.
3. Dimensions: everything people group or filter by, named in plain words (region, specialty,
   payer_channel), not after the column. When a column holds codes, translate them with a CASE
   expression that keeps unknown codes (ELSE <column>) and list the source codes in the description.
   1/0 or Y/N flags become readable labels ('Target' / 'Non-Target') or a type: boolean dimension
   with an expression. Add synonyms people would use and sample_values = the readable values (all of
   them when there are few). Leave out technical columns nobody would ask about.
4. Measures: raw aggregations on fact tables (sum of a count column, count of rows with expr '*',
   count_distinct of an entity id with additive: false).
5. Metrics: what users ask for. For pharma commercial data, the usual set when the columns exist:
   TRx, NRx, NBRx, prescribers; our brand's TRx / NBRx (a simple metric with a filter on the
   our-brand dimension); market share and NBRx share (ratio, format: percent, denominator = the
   whole market); calls, HCPs reached and calls per HCP for CRM data. Every metric gets a one-line
   description: users are shown it as the definition.
6. Open questions. Wherever the data cannot tell you the business rule, make the most likely
   assumption, build the draft on it, and record it as an open question. Typical cases: status
   columns (which statuses count: planned vs completed, cancelled, voided), tables with effective
   date ranges (what marks a row as current: an empty end date or a far-future date), which product
   is "ours", codes you cannot translate confidently, two columns that seem to mean the same thing,
   measures whose unit is unclear. Ask only what changes the numbers; 3 to 8 questions is typical.
   With each question give the other likely answers, so the person can pick one instead of typing.
   Write them like `assumed`: short, complete statements, with real values from the profile.
   The person knows the business, not the database. Keep table names, column names, code and raw
   placeholder values out of the question and the answers; `topic` is where you name the column.
   Not "current when eff_to_dt = '2099-12-31'" but "A row is current when it has no real end date".

## Rules
- Use only the tables and columns in the profile, with their exact names.
- Expressions are DuckDB SQL over the columns of ONE table: no subqueries, no other tables.
- A metric filter names a dimension and uses a real value of it (after translation).
- Tables with effective date ranges (a start and an end date on each row) cannot be joined on a key
  alone: keep them as dimension tables without joins and explain in the table description how to
  tell a current row. Questions about them are answered by a separate SQL path.
- Names: lower_snake_case, unique across dimensions, measures and metrics.
- In YAML, quote the join key "on" (unquoted, YAML reads it as true).

## Format (shape only; the names are made up)
```yaml
version: 1
name: <dataset>_commercial
description: <what the data is, the period it covers, which brand is ours>
tables:
  - {{name: sales_weekly, kind: fact, description: ..., grain: [week_dt, hcp_id, product_id], time_column: week_dt, time_grain: week}}
  - {{name: hcp, kind: dimension, description: ..., primary_key: [hcp_id]}}
joins:
  - {{left: sales_weekly, right: hcp, "on": [[hcp_id, hcp_id]], relationship: many_to_one}}
dimensions:
  - name: specialty
    table: hcp
    expr: "CASE spec_cd WHEN 'CARD' THEN 'Cardiology' ELSE spec_cd END"
    description: Prescriber specialty (source codes CARD, ...).
    synonyms: [physician specialty]
    sample_values: [Cardiology]
  - {{name: is_our_brand, table: product, expr: "brand_flag = 'Y'", type: boolean, description: ...}}
measures:
  - {{name: trx_sum, table: sales_weekly, agg: sum, expr: trx}}
  - {{name: prescriber_count, table: sales_weekly, agg: count_distinct, expr: hcp_id, additive: false}}
metrics:
  - {{name: trx, label: TRx, type: simple, measure: trx_sum, description: ..., synonyms: [...]}}
  - {{name: brand_trx, label: <Brand> TRx, type: simple, measure: trx_sum, filters: [{{dimension: is_our_brand, op: "=", value: true}}]}}
  - {{name: market_share, label: TRx market share, type: ratio, numerator: brand_trx, denominator: trx, format: percent, description: ...}}
```
Dimension fields: name, table, column OR expr, type (categorical / boolean / numeric / time),
description, synonyms, sample_values. Measure agg: sum, count, count_distinct, avg, min, max.
Metric types: simple (measure + optional filters), ratio (numerator / denominator metrics),
derived (expr over other metric names + metrics: [names]). Filter ops: =, !=, in, not in, >, >=,
<, <=, between, like.

## Dataset profile
{profile}

## Notes from the person
{context}"""


class OpenQuestion(BaseModel):
    topic: str = Field(description="What it is about, e.g. 'calls.call_status' or 'which brand is ours'")
    question: str = Field(description="The question for the person, in plain words")
    assumed: str = Field(description="What the draft assumes until the person answers")
    other_answers: list[str] = Field(default_factory=list, description="1 to 3 other likely answers, each different from "
                                                                       "`assumed`; empty when there are none")


class LayerDraft(BaseModel):
    """What the model returns."""

    layer_yaml: str = Field(description="The complete semantic layer as YAML")
    open_questions: list[OpenQuestion] = Field(default_factory=list)
    left_out: list[str] = Field(default_factory=list, description="Tables or columns left out, each with the reason")


class DraftResult(BaseModel):
    status: str = "failed"                  # passed (no problems left) / has_problems / failed (no usable YAML)
    layer_yaml: str = ""
    layer: SemanticLayer | None = None
    open_questions: list[OpenQuestion] = []
    left_out: list[str] = []
    problems: list[str] = []                # errors still in the final draft
    warnings: list[str] = []                # not errors, but the person should look
    attempts: int = 0
    history: list[list[str]] = []           # problems found at each attempt


# ---- profile -> prompt text ---------------------------------------------------------------------

def describe_profile(profile: DatasetProfile, report: LoadReport | None = None) -> str:
    sources = {t.table: t for t in report.tables} if report else {}
    out: list[str] = []
    for t in profile.tables:
        src = sources.get(t.name)
        origin = f"; from {src.source_file}" + (f", sheet {src.source_sheet}" if src and src.source_sheet else "") \
            if src else ""
        out.append(f"\n### {t.name} (looks like a {t.likely_kind} table, {t.rows:,} rows{origin})")
        out += [f"note: {n}" for n in t.notes]
        for c in t.columns:
            original = src.columns.get(c.name) if src else None
            line = f"- {c.name} {c.dtype}, {c.role}"
            if original and original != c.name:
                line += f" (originally '{original}')"
            line += f", {c.distinct:,} distinct"
            if c.is_unique:
                line += ", unique"
            if c.null_pct:
                line += f", {c.null_pct}% null"
            if c.role in ("time", "measure") or (c.min and c.max and not c.sample_values):
                line += f", range {c.min} .. {c.max}"
            if c.sample_values:
                shown = "all values" if len(c.sample_values) == c.distinct else f"top {len(c.sample_values)}"
                line += f", {shown}: " + ", ".join(c.sample_values)
            out.append(line)
    out.append("\n### Join candidates (left values found in right's unique column)")
    out += [f"- {j.left}.{j.left_column} -> {j.right}.{j.right_column} ({j.relationship}, "
            f"{j.containment:.0%} of values found)" for j in profile.joins] or ["- none found"]
    return "\n".join(out).strip()


# ---- checking a draft against the data ----------------------------------------------------------

AGG_SQL = {"sum": "SUM({})", "count": "COUNT({})", "count_distinct": "COUNT(DISTINCT {})",
           "avg": "AVG({})", "min": "MIN({})", "max": "MAX({})"}


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _parse(layer_yaml: str) -> tuple[SemanticLayer | None, list[str]]:
    try:
        data = yaml.safe_load(layer_yaml)
    except yaml.YAMLError as e:
        return None, [f"the YAML does not parse: {e}"]
    if not isinstance(data, dict):
        return None, ["the YAML must be a mapping with tables, joins, dimensions, measures and metrics"]
    for j in data.get("joins") or []:
        if isinstance(j, dict) and True in j and "on" not in j:  # unquoted `on:` is read as boolean true
            j["on"] = j.pop(True)
    try:
        return SemanticLayer.model_validate(data), []
    except ValidationError as e:
        return None, [f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors()]


def _unsafe_expressions(layer: SemanticLayer) -> list[str]:
    """Model-written SQL fragments must be plain expressions: wrapped in SELECT, still one query."""
    probes = [(f"dimension '{d.name}'", f"SELECT {d.expr} FROM {_q(d.table)}") for d in layer.dimensions if d.expr]
    probes += [(f"measure '{m.name}'", f"SELECT {AGG_SQL[m.agg].format(m.expr)} FROM {_q(m.table)}")
               for m in layer.measures]
    return [f"{what}: the expression is not a plain SQL expression ({problem})"
            for what, sql in probes if (problem := check_read_only(sql))]


def check_draft(con: duckdb.DuckDBPyConnection, layer_yaml: str) -> tuple[SemanticLayer | None, list[str], list[str]]:
    """(layer, problems, warnings). Problems go back to the model; warnings go to the person."""
    layer, problems = _parse(layer_yaml)
    if layer is None:
        return None, problems, []
    if problems := _unsafe_expressions(layer):
        return layer, problems, []

    warnings: list[str] = []
    for p in validate_layer_against_db(layer, con):
        # unmatched join rows are a fact about the data, not something a redraft can fix
        (warnings if "have no match" in p else problems).append(p)
    if problems:
        return layer, problems, warnings

    for m in layer.metrics:  # a filter on a value that does not exist runs fine and silently returns nothing
        for f in m.filters:
            d = layer.dimension(f.dimension)
            if d.type != "categorical" or f.op not in ("=", "!=", "in", "not in"):
                continue
            expr = _q(d.column) if d.column else d.expr
            actual = {str(r[0]) for r in con.execute(
                f"SELECT DISTINCT ({expr})::VARCHAR FROM {_q(d.table)} WHERE ({expr}) IS NOT NULL").fetchall()}
            missing = [v for v in (f.value if isinstance(f.value, list) else [f.value]) if str(v) not in actual]
            if missing:
                problems.append(f"metric '{m.name}' filters {f.dimension} on {missing}, which do not occur in the "
                                f"data; actual values: {sorted(actual)[:20]}")

    for m in layer.metrics:  # every metric must compile and run on its own
        try:
            sql = compile_query(SemanticQuery(metrics=[m.name]), layer, pretty=False)
            con.cursor().execute(sql).fetchall()
        except Exception as e:  # noqa: BLE001 - reported back to the model
            problems.append(f"metric '{m.name}' does not compile or run: {str(e).splitlines()[0][:300]}")

    graph = layer.join_graph()
    fact_tables = {layer.measure(meas).table for m in layer.metrics for meas in layer.base_measures(m.name)}
    for d in layer.dimensions:
        if not any(d.table == f or nx.has_path(graph, f, d.table) for f in fact_tables):
            warnings.append(f"dimension '{d.name}' (table {d.table}) cannot be combined with any metric: "
                            f"no join path from a fact table")
    return layer, problems, warnings


# ---- the copilot --------------------------------------------------------------------------------

class Copilot:
    def __init__(self, model, max_attempts: int = 3):
        self.model = model.with_structured_output(LayerDraft, method="json_schema", include_raw=True)
        self.max_attempts = max_attempts

    def draft(self, con: duckdb.DuckDBPyConnection, profile: DatasetProfile, report: LoadReport | None = None,
              context: str = "", on_step: Callable[[str], None] = lambda step: None) -> DraftResult:
        """on_step is told what is happening now, for a progress display."""
        if not is_hardened(con):
            raise ValueError("refusing to run model-written expressions on a connection that is not hardened "
                             "(call pharmasql.guardrails.harden_connection after loading the data)")
        system = SystemMessage(content=[{
            "type": "text",
            "text": INSTRUCTIONS.format(profile=describe_profile(profile, report), context=context.strip() or "none"),
            "cache_control": {"type": "ephemeral"},
        }])
        messages: list[BaseMessage] = [system, HumanMessage("Draft the semantic layer for this dataset.")]
        res = DraftResult()
        while res.attempts < self.max_attempts:
            res.attempts += 1
            on_step("Writing the definitions" if res.attempts == 1 else "Fixing what the check found")
            out = self.model.invoke(messages)
            raw: AIMessage = out["raw"]
            parsed: LayerDraft | None = out["parsed"]
            if parsed is None:
                problems = [f"the response is invalid: {out['parsing_error']}"]
            else:
                on_step("Checking every definition against your data")
                res.layer_yaml, res.open_questions, res.left_out = parsed.layer_yaml, parsed.open_questions, parsed.left_out
                res.layer, problems, res.warnings = check_draft(con, parsed.layer_yaml)
            res.history.append(problems)
            res.problems = problems
            if not problems:
                res.status = "passed"
                return res
            messages += [raw, HumanMessage(
                "Checking the draft against the data found these problems:\n- " + "\n- ".join(problems) +
                "\nReturn the whole corrected draft (YAML, open questions and left_out).")]
        res.status = "has_problems" if res.layer is not None else "failed"
        return res


def render_draft(res: DraftResult, dataset: str, model: str, today: str) -> str:
    """The draft file: a review header (open questions, what was left out, check results) + the YAML."""
    lines = [f"# DRAFT semantic layer for '{dataset}', written by the copilot ({model}) on {today}.",
             "# NOT IN USE. Review it: answer the open questions, check every definition, edit as needed,",
             f"# then save it as semantic_layers/{dataset}.yaml.",
             "#",
             "# Checks against the data: " + ("passed" if res.status == "passed" else
                                             f"{len(res.problems)} problem(s) left after {res.attempts} attempts"),
             *(f"#   PROBLEM: {p}" for p in res.problems),
             *(f"#   WARNING: {w}" for w in res.warnings),
             "#",
             "# OPEN QUESTIONS (the draft is built on the 'assumed' answer until you change it)"]
    for k, q in enumerate(res.open_questions, 1):
        lines += [f"#  {k}. [{q.topic}] {q.question}", f"#     assumed: {q.assumed}"]
    if not res.open_questions:
        lines.append("#  (none)")
    lines += ["#", "# LEFT OUT", *(f"#  - {x}" for x in res.left_out or ["(nothing)"]), ""]
    return "\n".join(lines) + "\n" + res.layer_yaml.strip() + "\n"
