"""What the web page shows: labels, cells that match the answer's formatting, and how a question was read."""

import datetime as dt
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pharmasql.api import DatasetSource, create_app
from pharmasql.display import describe_columns, explain, format_cells, humanize, pretty_sql
from pharmasql.evals import QueryResult
from pharmasql.semantic import SemanticQuery, load_layer

ROOT = Path(__file__).resolve().parents[1]
LAYER = load_layer(ROOT / "semantic_layers" / "diabetes.yaml")


def show(columns, rows, query=None):
    result = QueryResult(columns=columns, rows=rows)
    query = SemanticQuery.model_validate(query) if query else None
    headers = describe_columns(result, query, LAYER)
    return headers, format_cells(result, headers, query)


@pytest.mark.parametrize("name, label", [("territory_name", "Territory"), ("hcp_id", "HCP ID"), ("pct_change", "% change"),
                                         ("normaglyn_trx_q1", "Normaglyn TRx Q1"), ("region", "Region")])
def test_column_names_become_labels(name, label):
    assert humanize(name) == label


def test_metric_labels_percentages_and_months_come_from_the_query():
    headers, cells = show(["metric_time", "market_share"], [(dt.date(2025, 1, 1), 0.11647)],
                          {"metrics": ["market_share"], "time": {"grain": "month", "start": "2025-01-01"}})
    assert [(h.label, h.kind, h.measure) for h in headers] == [("Month", "date", False), ("TRx market share", "percent", True)]
    assert cells == [["Jan 2025", "11.6%"]]


def test_period_comparisons():
    headers, cells = show(["trx", "trx_previous", "trx_change", "trx_change_pct"], [(1155, 1111, 44, 0.0396)],
                          {"metrics": ["trx"], "time": {"start": "2026-04-01", "end": "2026-06-30", "compare_to": "previous_period"}})
    assert [h.label for h in headers] == ["TRx", "TRx, previous", "TRx, change", "TRx, % change"]
    assert cells == [["1,155", "1,111", "44", "4.0%"]]


def test_model_written_sql_has_only_names_and_values_to_go_by():
    headers, cells = show(["hcp_id", "year", "trx", "pct_change"], [(101, 2025, 12345, 0.04), (102, 2025, 7, None)])
    assert [h.kind for h in headers] == ["text", "text", "number", "percent"]
    assert cells == [["101", "2025", "12,345", "4.0%"], ["102", "2025", "7", "-"]]
    headers, cells = show(["pct_change"], [(3.96,), (0.5,)])          # already in percent: never multiplied again
    assert headers[0].kind == "number" and cells == [["4.0"], ["0.500"]]


def test_explain_reads_the_query_not_a_model():
    q = SemanticQuery.model_validate({
        "metrics": ["market_share"], "dimensions": ["region"], "limit": 5,
        "filters": [{"dimension": "payer_channel", "op": "in", "value": ["Commercial", "Medicaid"]}],
        "time": {"start": "2026-04-01", "end": "2026-06-30", "grain": "month"}})
    facts = {f.label: f.value for f in explain(q, LAYER)}
    assert facts["Measure"] == "TRx market share" and facts["Split by"] == "Region"
    assert facts["Only where"] == "Payer channel is one of Commercial, Medicaid"
    assert facts["Period"] == "1 Apr 2026 to 30 Jun 2026, by month" and facts["Limited to"] == "5 rows"
    assert facts["TRx market share means"] == "Glucavex TRx as a share of total market TRx"   # no notes to the model
    assert {f.label: f.value for f in explain(SemanticQuery(metrics=["trx"]), LAYER)}["Period"] == "all the data"


def test_pretty_sql_never_breaks_what_it_cannot_read():
    assert pretty_sql("select a from t").splitlines()[0] == "SELECT"
    assert pretty_sql("select from where (") == "select from where ("


def test_the_page_is_served_beside_the_api():
    client = TestClient(create_app([DatasetSource("diabetes", ROOT / "semantic_layers" / "diabetes.yaml", lambda: None)]))
    page = client.get("/")
    assert page.status_code == 200 and "Pharma Semantic SQL" in page.text and page.headers["cache-control"] == "no-cache"
    assert "script-src 'self'" in page.text                           # nothing from other sites can run
    for page in ("index", "chat", "setup"):                           # every file a page names is there
        text = client.get(f"/{page}.html").text
        assert "Content-Security-Policy" in text and "'unsafe" not in text
        for f in re.findall(r'(?:src|href)="([\w./-]+\.(?:js|css|svg|woff2))"', text):
            assert client.get("/" + f.lstrip("/")).status_code == 200, f
    assert client.get("/health").json() == {"status": "ok"}           # API routes win over files
    assert client.get("/../.env").status_code == client.get("/%2e%2e/.env").status_code == 404
