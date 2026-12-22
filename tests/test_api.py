"""The HTTP API with stand-in assistants (no API calls): response shape, JSON-safe rows, errors that
reveal nothing, datasets loaded once, and no access for other websites."""

import datetime as dt
import threading
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from pharmasql.api import MAX_ROWS_RETURNED, DatasetSource, Page, create_app, discover_datasets
from pharmasql.assistant import Analysis, Answer, Assistant, PartResult
from pharmasql.evals import QueryResult
from pharmasql.llm import Interpretation
from pharmasql.semantic import SemanticQuery, load_layer

ROOT = Path(__file__).resolve().parents[1]
DIABETES_LAYER = ROOT / "semantic_layers" / "diabetes.yaml"


class FakeAssistant:
    """Plays back one Answer per question and records how it was asked."""

    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.asked = answer, error, []
        self.layer = load_layer(DIABETES_LAYER)
        self.data_range = "rx_weekly 2024-07-05 to 2026-06-26 (weekly)"

    def ask(self, question, analyst=False, history=None):
        self.asked.append((question, analyst))
        self.history = history
        if self.error:
            raise self.error
        return self.answer


def answer(**kw) -> Answer:
    base = dict(question="q", route="semantic", status="answered", text="TRx was 100.")
    return Answer(**{**base, **kw})


def part(rows, columns=("week", "trx"), **kw) -> PartResult:
    return PartResult(question="q", sql="SELECT 1", result=QueryResult(columns=list(columns), rows=rows),
                      query=SemanticQuery(metrics=["trx"]), **kw)


def client_for(fake, builds=None) -> TestClient:
    def build():
        if builds is not None:
            builds.append(1)
        return fake
    return TestClient(create_app([DatasetSource("diabetes", DIABETES_LAYER, build)]))


# ---- endpoints ----------------------------------------------------------------------------------

def test_health():
    assert client_for(FakeAssistant()).get("/health").json() == {"status": "ok"}


def test_datasets_on_disk_need_data_and_an_approved_layer():
    names = [name for name, _, _ in discover_datasets(ROOT)]
    assert names == ["diabetes", "immunology"]  # drafts in semantic_layers/drafts never count


def test_datasets_lists_without_loading_the_data():
    builds = []
    res = client_for(FakeAssistant(), builds).get("/datasets").json()
    assert res[0]["name"] == "diabetes" and res[0]["loaded"] is False
    assert "Glucavex" in res[0]["description"] and builds == []


def test_ask_returns_answer_parts_and_json_safe_rows():
    rows = [(dt.date(2026, 6, 26), Decimal("12.5")), (dt.date(2026, 6, 19), 7)]
    fake = FakeAssistant(answer(parts=[part(rows)], suggestion="Analyst mode could add more.",
                                analysis=Analysis(triggers=["many groups"], suggested=True)))
    res = client_for(fake).post("/ask", json={"question": "  TRx by week?  ", "analyst": True})
    assert res.status_code == 200
    body = res.json()
    assert fake.asked == [("TRx by week?", True)]                 # trimmed; analyst flag passed through
    assert (body["route"], body["status"], body["answer"]) == ("semantic", "answered", "TRx was 100.")
    assert body["suggestion"] == "Analyst mode could add more." and body["analysis"]["triggers"] == ["many groups"]
    p = body["parts"][0]
    assert p["rows"] == [["2026-06-26", 12.5], ["2026-06-19", 7]]
    assert p["columns"] == ["week", "trx"] and p["query"] == {"metrics": ["trx"]}
    assert p["cells"] == [["26 Jun 2026", "12.5"], ["19 Jun 2026", "7"]] and p["headers"][1]["label"] == "TRx"
    assert p["total_rows"] == 2 and p["truncated"] is False and p["source"] == "semantic"
    assert body["data_range"].startswith("rx_weekly") and body["seconds"] >= 0


def test_follow_ups_pass_the_chat_and_return_how_it_was_understood():
    fake = FakeAssistant(answer(question="What about Q1?", understood_as="TRx in Q1 2026?"))
    client = client_for(fake)
    turn = {"question": "TRx in Q2 2026?", "answer": "TRx was 100."}
    body = client.post("/ask", json={"question": "What about Q1?", "history": [turn]}).json()
    assert (body["question"], body["understood_as"]) == ("What about Q1?", "TRx in Q1 2026?")
    assert [t.question for t in fake.history] == ["TRx in Q2 2026?"] and fake.history[0].answer == "TRx was 100."
    client.post("/ask", json={"question": "TRx?"})
    assert fake.history == []                                     # no history sent: a new chat


def test_long_results_are_cut_for_the_screen():
    rows = [(f"H{i}", i) for i in range(MAX_ROWS_RETURNED + 100)]
    body = client_for(FakeAssistant(answer(parts=[part(rows, ("hcp", "trx"))]))).post(
        "/ask", json={"question": "q"}).json()
    p = body["parts"][0]
    assert len(p["rows"]) == MAX_ROWS_RETURNED and p["total_rows"] == MAX_ROWS_RETURNED + 100 and p["truncated"]


def test_non_answer_routes_are_still_answers():
    fake = FakeAssistant(answer(route="clarify", status="clarify", text="Calls can't be split by pharmacy channel."))
    body = client_for(fake).post("/ask", json={"question": "q"}).json()
    assert body["status"] == "clarify" and body["parts"] == []


@pytest.mark.parametrize("payload, code", [
    ({"question": ""}, 422),
    ({"question": "x" * 1001}, 422),
    ({}, 422),
    ({"question": "q", "dataset": "oncology"}, 404),
])
def test_bad_requests(payload, code):
    res = client_for(FakeAssistant(answer())).post("/ask", json=payload)
    assert res.status_code == code
    if code == 404:
        assert "available: ['diabetes']" in res.json()["detail"]


def test_internal_errors_reveal_nothing():
    fake = FakeAssistant(error=RuntimeError("secret path C:/Users/x/.env and key sk-ant-123"))
    res = client_for(fake).post("/ask", json={"question": "q"})
    assert res.status_code == 500
    assert "secret" not in res.text and "sk-ant" not in res.text and "internal error" in res.json()["detail"]


def test_a_dataset_is_loaded_once_even_with_parallel_first_questions():
    builds = []
    client = client_for(FakeAssistant(answer()), builds)
    threads = [threading.Thread(target=client.post, args=("/ask",), kwargs={"json": {"question": "q"}})
               for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert builds == [1]
    assert client.get("/datasets").json()[0]["loaded"] is True


# ---- browser access -----------------------------------------------------------------------------

PREFLIGHT = {"access-control-request-method": "POST", "access-control-request-headers": "content-type",
             "access-control-request-private-network": "true"}


@pytest.mark.parametrize("origin, allowed", [
    ("http://localhost:5173", True),
    ("http://127.0.0.1:8080", True),
    ("https://my-ui.example", True),                 # added with --allow-origin
    ("https://evil.example", False),
    ("https://localhost.evil.example", False),
])
def test_only_this_machine_and_added_origins_may_call(origin, allowed):
    app = create_app([DatasetSource("diabetes", DIABETES_LAYER, FakeAssistant)], extra_origins=["https://my-ui.example"])
    res = TestClient(app).options("/ask", headers={"origin": origin, **PREFLIGHT})
    assert (res.headers.get("access-control-allow-origin") == origin) is allowed
    assert (res.headers.get("access-control-allow-private-network") == "true") is allowed


# ---- through the real pipeline ------------------------------------------------------------------

class Scripted:
    def __init__(self, answers):
        self.answers, self.schema = list(answers), Interpretation

    def with_structured_output(self, schema, method, include_raw):
        self.schema = schema
        return self

    def invoke(self, messages):
        a = self.answers.pop(0)
        if isinstance(a, dict):
            return {"raw": AIMessage(content=str(a)), "parsed": self.schema.model_validate(a), "parsing_error": None}
        return AIMessage(content=a)


def test_real_assistant_through_the_api(diabetes):
    con, _ = diabetes
    plan = {"parts": [{"question": "TRx by region", "query": {"metrics": ["trx"], "dimensions": ["region"]}}]}
    assistant = Assistant(con, load_layer(DIABETES_LAYER), Scripted([plan]), Scripted(["West led."]), votes=1)
    body = client_for(assistant).post("/ask", json={"question": "TRx by region?"}).json()
    assert body["route"] == "semantic" and body["answer"] == "West led."
    p = body["parts"][0]
    assert p["columns"] == ["region", "trx"] and len(p["rows"]) == 5 and "GROUP BY" in p["sql"].upper()


def test_the_built_page_wins_and_old_pages_still_open(tmp_path):
    from fastapi import FastAPI

    built, old = tmp_path / "dist", tmp_path / "frontend"
    for folder, files in ((built, {"index.html": "new"}), (old, {"index.html": "old", "setup.html": "definitions"})):
        folder.mkdir()
        for name, text in files.items():
            (folder / name).write_text(text)
    app = FastAPI()
    app.mount("/", Page([built, old]))
    client = TestClient(app)
    assert client.get("/").text == "new"
    assert client.get("/setup.html").text == "definitions"
    assert client.get("/setup.html").headers["cache-control"] == "no-cache"
    assert client.get("/missing.html").status_code == 404
