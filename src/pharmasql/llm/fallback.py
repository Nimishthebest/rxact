"""SQL fallback: an LLM (Sonnet) writes SQL for questions the semantic layer cannot express.

What goes in:   a question, the HARDENED DuckDB connection, the semantic layer, a chat model
What comes out: a FallbackResult: the SQL, the assumptions the model made, and the result table,
                or a reason it could not answer
Who calls it:   the Assistant's "fallback" node, for routes "unsupported" (formulary, set logic, mix)
                and "failed" (the governed path could not build a valid query)

This path is less trustworthy than the compiler, so it is fenced in:
- The model sees the real schema, the layer's business definitions (what "our brand" means, how
  formulary dates work, how tables join) and the actual values of short text columns, so it does
  not have to guess spellings or codes.
- Its SQL must pass check_read_only (one SELECT) and runs on a hardened connection (no files,
  no network) with a time limit and row cap. Errors go back to the model once.
- The answer says the numbers came from model-written SQL, not from the governed metrics.
"""

from __future__ import annotations

import duckdb
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field, model_validator

from pharmasql.evals.compare import QueryResult, check_read_only, run_query
from pharmasql.guardrails import is_hardened
from pharmasql.semantic.models import SemanticLayer

MAX_LISTED_VALUES = 20

INSTRUCTIONS = """\
You write ONE read-only DuckDB SELECT query that answers a business question about pharma commercial
data. These questions could not be answered by the standard metrics, so be careful and explicit.

Rules
- Exactly one SELECT (WITH ... SELECT is fine). Never write, create, copy or attach anything.
- Use only the tables and columns listed below, and the exact text values listed for them.
- Follow the business definitions below (they are the agreed meaning of each term).
- Calendar periods: Q2 2026 = 2026-04-01..2026-06-30. Relative periods ("last 8 weeks") count back
  from the latest date in the data, not today.
- Tables with effective date ranges (formulary status, alignments): a row applies on day D when
  start <= D AND (end IS NULL OR end >= D). Sources mark "still current" either with an empty end
  date or with a far-future date such as 2099-12-31; the business definitions below say which.
  Count distinct entities (e.g. plans), not rows, because a status can change over time.
- Ratios as fractions (0.25, not 25). Give columns short, readable names.
- Prefer a small, readable result: aggregate, and keep at most a few hundred rows.
- List every assumption you made that the question did not state (for example "status as of
  2025-12-31" or "all products").
- If the data cannot answer the question at all, set cannot_answer = true and explain why.

## Tables and columns (DuckDB types; text columns with few values list them all)
{schema}

## How tables join
{joins}

## Business definitions
{definitions}

Data covers {data_range}."""


class FallbackSQL(BaseModel):
    """What the model returns."""

    sql: str | None = Field(None, description="One DuckDB SELECT statement, no trailing semicolon")
    assumptions: list[str] = Field(default_factory=list, description="Choices made that the question did not state")
    cannot_answer: bool = False
    reason: str | None = Field(None, description="Why the data cannot answer (cannot_answer only)")

    @model_validator(mode="after")
    def _shape(self) -> FallbackSQL:
        if self.cannot_answer and not self.reason:
            raise ValueError("cannot_answer needs a reason")
        if not self.cannot_answer and not self.sql:
            raise ValueError("give sql, or set cannot_answer")
        return self


class FallbackResult(BaseModel):
    question: str
    status: str = "failed"            # answered / cannot_answer / failed
    sql: str | None = None
    assumptions: list[str] = []
    result: QueryResult | None = None
    reason: str | None = None
    attempts: int = 0
    errors: list[str] = []


# ---- prompt -----------------------------------------------------------------------------------

def describe_schema_with_values(con: duckdb.DuckDBPyConnection, max_values: int = MAX_LISTED_VALUES) -> str:
    """table(column TYPE, ...) per table; short text columns also list their actual values."""
    cols = con.execute("SELECT table_name, column_name, data_type FROM information_schema.columns "
                       "ORDER BY table_name, ordinal_position").fetchall()
    tables: dict[str, list[str]] = {}
    for table, column, dtype in cols:
        text = f"{column} {dtype}"
        if dtype == "VARCHAR":
            values = con.execute(f'SELECT DISTINCT "{column}" FROM "{table}" WHERE "{column}" IS NOT NULL '
                                 f"ORDER BY 1 LIMIT {max_values + 1}").fetchall()
            if len(values) <= max_values:
                text += " [" + ", ".join(repr(v[0]) for v in values) + "]"
        tables.setdefault(table, []).append(text)
    return "\n".join(f"- {t}({', '.join(c)})" for t, c in tables.items())


def describe_layer(layer: SemanticLayer) -> tuple[str, str]:
    """(joins, definitions) in plain text, from the semantic layer."""
    joins = "\n".join(f"- {j.left}." + " AND ".join(f"{lc} = {j.right}.{rc}" for lc, rc in j.on) for j in layer.joins)
    defs = [f"- table {t.name}: {' '.join(t.description.split())}" for t in layer.tables if t.description]
    for d in layer.dimensions:
        how = d.column or d.expr
        if d.description:
            defs.append(f"- {d.name} = {d.table}.{how}: {' '.join(d.description.split())}")
    for m in layer.metrics:
        if m.description:
            defs.append(f"- {m.label or m.name}: {' '.join(m.description.split())}")
    return joins, "\n".join(defs)


# ---- writer -----------------------------------------------------------------------------------

class FallbackSQLWriter:
    def __init__(self, con: duckdb.DuckDBPyConnection, layer: SemanticLayer, model, data_range: str,
                 max_attempts: int = 2):
        if not is_hardened(con):
            raise ValueError("refusing to run model-written SQL on a connection that is not hardened "
                             "(call pharmasql.guardrails.harden_connection first)")
        self.con = con
        self.max_attempts = max_attempts
        self.model = model.with_structured_output(FallbackSQL, method="json_schema", include_raw=True)
        joins, definitions = describe_layer(layer)
        self.system = SystemMessage(content=[{
            "type": "text",
            "text": INSTRUCTIONS.format(schema=describe_schema_with_values(con), joins=joins,
                                        definitions=definitions, data_range=data_range),
            "cache_control": {"type": "ephemeral"},
        }])

    def answer(self, question: str) -> FallbackResult:
        res = FallbackResult(question=question)
        messages: list[BaseMessage] = [self.system, HumanMessage(question)]
        while res.attempts < self.max_attempts:
            res.attempts += 1
            out = self.model.invoke(messages)
            raw: AIMessage = out["raw"]
            parsed: FallbackSQL | None = out["parsed"]
            if parsed is None:
                problem = f"the response is invalid: {out['parsing_error']}"
            elif parsed.cannot_answer:
                res.status, res.reason = "cannot_answer", parsed.reason
                return res
            else:
                res.sql, res.assumptions = parsed.sql.strip().rstrip(";").strip(), parsed.assumptions
                problem = check_read_only(res.sql)
                if problem is None:
                    try:  # a cursor per call: evals ask in parallel threads; it inherits the hardening
                        res.result = run_query(self.con.cursor(), res.sql)
                        res.status = "answered"
                        return res
                    except Exception as e:  # noqa: BLE001 - database errors go back to the model
                        problem = f"{type(e).__name__}: {str(e).splitlines()[0][:300]}"
            res.errors.append(problem)
            messages += [raw, HumanMessage(f"That query failed: {problem}\nReturn a corrected query.")]
        res.status = "failed"
        res.reason = res.errors[-1] if res.errors else "no valid query"
        return res
