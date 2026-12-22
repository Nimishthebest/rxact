"""A person's own dataset, end to end through the API with a stand-in copilot (no API calls):
upload -> tables shown -> definitions drafted -> edited -> approved -> in the dataset list."""

import io
import threading
import time
from pathlib import Path

import pandas as pd
import pytest
import yaml
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from pharmasql.api import DatasetSource, create_app
from pharmasql.ingest import connect, load_files
from pharmasql.llm.copilot import Copilot, LayerDraft, OpenQuestion
from pharmasql.llm.suggest import Suggester
from pharmasql.semantic import SemanticLayer
from pharmasql.uploads import Uploads

LAYER = """
name: oncology
description: Monthly prescriptions for an oncology market.
tables:
  - {name: sales, kind: fact, grain: [month, product_id], time_column: month, time_grain: month}
  - {name: products, kind: dimension, primary_key: [product_id]}
joins:
  - {left: sales, right: products, "on": [[product_id, product_id]]}
dimensions:
  - {name: product_name, table: products, column: product_name, sample_values: [Onca, Rival]}
  - {name: is_our_brand, table: products, expr: "ours = 'Y'", type: boolean}
measures:
  - {name: trx_sum, table: sales, agg: sum, expr: trx}
metrics:
  - {name: trx, label: TRx, type: simple, measure: trx_sum, description: All prescriptions.}
  - {name: brand_trx, label: Onca TRx, type: simple, measure: trx_sum, filters: [{dimension: is_our_brand, op: "=", value: true}]}
  - {name: share, label: Onca share, type: ratio, numerator: brand_trx, denominator: trx, format: percent}
"""


def workbook() -> bytes:
    out = io.BytesIO()
    with pd.ExcelWriter(out) as w:
        pd.DataFrame({"Month": pd.to_datetime(["2026-01-01", "2026-01-01", "2026-02-01"]), "Product ID": ["P1", "P2", "P1"],
                      "TRx": [30, 70, 100]}).to_excel(w, sheet_name="Sales", index=False)
        pd.DataFrame({"Product ID": ["P1", "P2"], "Product Name": ["Onca", "Rival"],
                      "Ours": ["Y", "N"]}).to_excel(w, sheet_name="Products", index=False)
    return out.getvalue()


class Scripted:
    """Plays the copilot's model: one LayerDraft (or exception) per call. gate: hold the reply until it is set."""

    def __init__(self, *replies):
        self.replies, self.prompts, self.gate = list(replies), [], threading.Event()
        self.gate.set()

    def with_structured_output(self, *_, **__):
        return self

    def invoke(self, messages):
        self.prompts.append(messages[0].content[0]["text"])
        self.gate.wait(5)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return {"raw": AIMessage(content=""), "parsed": reply, "parsing_error": None}


def drafted(text=LAYER) -> LayerDraft:
    return LayerDraft(layer_yaml=text, left_out=[], open_questions=[
        OpenQuestion(topic="brand", question="Which brand is yours?", assumed="Onca", other_answers=["Rival"])])


class ReadyAssistant:
    def __init__(self, con, layer):
        self.con, self.layer, self.data_range = con, layer, ""


@pytest.fixture
def make(tmp_path):
    def build(*replies):
        model = Scripted(*replies)
        return TestClient(create_app([], uploads=Uploads(tmp_path, lambda: Copilot(model), ReadyAssistant))), model
    return build


def send(client, *files, name="Oncology 2026"):
    return client.post("/uploads", files=[("files", f) for f in files or [("market.xlsx", workbook())]], data={"name": name})


def wait(client, name="oncology_2026"):
    for _ in range(200):
        body = client.get(f"/uploads/{name}").json()
        if body["status"] != "drafting":
            return body
        time.sleep(0.02)
    raise AssertionError("still drafting")


def test_from_files_to_a_dataset_you_can_ask(make, tmp_path):
    client, model = make(drafted())
    res = send(client)
    assert res.status_code == 201
    body = res.json()
    assert (body["name"], body["status"]) == ("oncology_2026", "uploaded")
    sales = next(t for t in body["tables"] if t["name"] == "sales")
    assert sales["rows"] == 3 and sales["source"] == "market.xlsx, sheet Sales"
    assert [c["name"] for c in sales["columns"]] == ["Month", "Product ID", "TRx"]      # as in the file
    assert "sales.product_id matches products.product_id" in body["joins"]
    assert client.get("/datasets").json() == []                                        # nothing to ask yet

    assert client.post("/uploads/oncology_2026/draft", json={"notes": "Onca is ours."}).status_code == 202
    body = wait(client)
    assert body["status"] == "review" and "Onca is ours." in model.prompts[0]
    assert body["review"]["questions"][0]["other_answers"] == ["Rival"]
    metrics = {m["name"]: m for m in body["review"]["metrics"]}
    assert metrics["trx"]["total"] == "200" and metrics["share"]["total"] == "65.0%"
    assert metrics["brand_trx"]["formula"] == "Sum of trx in sales, only where it is our brand"
    assert metrics["share"]["formula"] == "Onca TRx divided by TRx"

    edits = [{"name": "trx", "label": "Total scripts", "description": "New plus refills."}]
    res = client.post("/uploads/oncology_2026/approve", json={"metrics": edits})
    assert res.status_code == 200 and res.json()["status"] == "approved"
    listed = client.get("/datasets").json()
    assert [(d["name"], d["uploaded"], d["loaded"]) for d in listed] == [("oncology_2026", True, True)]
    assert listed[0]["examples"][:2] == ["What is Total scripts by month?", "What is Total scripts by product?"]
    saved = yaml.safe_load((tmp_path / "oncology_2026" / "layer.yaml").read_text(encoding="utf-8"))
    assert saved["metrics"][0]["label"] == "Total scripts" and saved["metrics"][0]["description"] == "New plus refills."


def test_a_restart_keeps_drafts_and_approved_datasets(make):
    client, _ = make(drafted())
    send(client)
    client.post("/uploads/oncology_2026/draft", json={})
    wait(client)
    again, _ = make()                                                                  # a new server, same folder
    assert again.get("/uploads/oncology_2026").json()["review"]["metrics"][0]["total"] == "200"
    assert again.post("/uploads/oncology_2026/approve", json={}).status_code == 200
    third, _ = make()
    assert [d["name"] for d in third.get("/datasets").json()] == ["oncology_2026"]
    assert third.get("/uploads/oncology_2026").json()["status"] == "approved"


def test_answers_go_into_the_next_draft_and_a_failed_one_keeps_the_earlier(make):
    client, model = make(drafted(), drafted(), RuntimeError("secret sk-ant-123"))
    send(client)
    client.post("/uploads/oncology_2026/draft", json={})
    wait(client)
    answer = {"topic": "brand", "question": "Which brand is yours?", "assumed": "Rival"}
    client.post("/uploads/oncology_2026/draft", json={"answers": [answer]})
    wait(client)
    assert "ANSWER: Rival" in model.prompts[1] and "Your previous draft" in model.prompts[1]
    client.post("/uploads/oncology_2026/draft", json={"answers": [answer]})
    body = wait(client)
    assert body["status"] == "review" and "earlier ones" in body["error"] and "sk-ant" not in str(body)


class Typist:
    """Plays the suggestion model: continues the typed text, or raises."""

    def __init__(self, reply):
        self.reply, self.seen = reply, []

    def invoke(self, messages):
        self.seen.append((messages[0].content[0]["text"], messages[1].content))
        if isinstance(self.reply, Exception):
            raise self.reply
        return AIMessage(content=self.reply)


def test_typing_gets_a_suggestion_made_from_the_data(tmp_path):
    typist = Typist("Our brand is Onca.")
    client = TestClient(create_app([], uploads=Uploads(tmp_path, lambda: Copilot(Scripted(drafted())), ReadyAssistant,
                                                       lambda: Suggester(typist))))
    send(client)

    def suggest(**body):
        return client.post("/uploads/oncology_2026/suggest", json=body)

    assert suggest(box="notes", text="Our brand is").json() == {"text": " Onca."}
    facts, asked = typist.seen[0]
    assert "Onca, Rival" in facts and asked.endswith("Our brand is")
    assert suggest(box="meaning", about="trx", text="Our brand is").json() == {"text": ""}       # nothing drafted yet
    client.post("/uploads/oncology_2026/draft", json={})
    wait(client)
    assert suggest(box="meaning", about="share", text="Our brand is").json() == {"text": " Onca."}
    assert "'Onca share'" in typist.seen[-1][1] and "Onca TRx divided by TRx" in typist.seen[-1][1]
    suggest(box="answer", about="Which brand is yours?", text="Our brand is")
    assert "Which brand is yours?" in typist.seen[-1][1]
    typist.reply = RuntimeError("secret sk-ant-123")                                            # never an error on the page
    assert suggest(box="notes", text="Our brand is").json() == {"text": ""}
    assert client.post("/uploads/nope/suggest", json={"box": "notes", "text": "Our brand"}).status_code == 404


@pytest.mark.parametrize("typed, reply, added", [
    ("Our brand is", "Our brand is Onca.", " Onca."),
    ("Our brand is ", "Our brand is Onca.", "Onca."),
    ("Total presc", "Total prescriptions, new and refills.", "riptions, new and refills."),
    ("Our brand is", "Our brand is", ""),                       # nothing to add
    ("Our brand is", "Our Brand is Onca.", ""),                 # changed the person's words
    ("Our brand is", "Sure! Our brand is Onca.", ""),           # a remark
    ("Our brand is", "Our brand is Onca.\n\nNote: I assumed", " Onca."),
    ("Our brand is On", "Our brand is On**ca**.", "ca."),
    ("Total scripts", "Total scripts from rx_weekly.", ""),     # a raw table name
    ("Onca launched in", "Onca launched in 2020.", ""),         # a fact it can't know
    ("Our brand is", "Our brand is Onca, as the data shows.", ""),
    ("Our brand is", "Our brand is " + "very " * 30, ""),
    ("ab", "abc", ""),                                          # too short to ask about
])
def test_a_suggestion_only_ever_continues_what_was_typed(typed, reply, added):
    assert Suggester(Typist(reply)).suggest("facts", "notes", typed) == added


def test_a_long_text_is_continued_from_its_end():
    typist = Typist("")
    Suggester(typist).suggest("facts", "notes", "word " * 500 + "the end")
    assert len(typist.seen[0][1]) < 700 and typist.seen[0][1].endswith("the end")


def test_progress_while_drafting_and_no_second_draft_at_once(make):
    client, model = make(drafted())
    send(client)
    model.gate.clear()
    client.post("/uploads/oncology_2026/draft", json={})
    body = client.get("/uploads/oncology_2026").json()
    assert body["status"] == "drafting" and body["step"] and body["review"] is None
    assert client.post("/uploads/oncology_2026/draft", json={}).status_code == 409
    assert client.post("/uploads/oncology_2026/approve", json={}).status_code == 400
    model.gate.set()
    assert wait(client)["status"] == "review"


def test_a_failed_first_draft_can_be_tried_again(make):
    client, _ = make(RuntimeError("boom"), drafted())
    send(client)
    client.post("/uploads/oncology_2026/draft", json={})
    body = wait(client)
    assert body["status"] == "failed" and "boom" not in body["error"]
    client.post("/uploads/oncology_2026/draft", json={})
    assert wait(client)["status"] == "review"


def test_removing_a_metric_others_need_is_explained(make):
    client, _ = make(drafted())
    send(client)
    client.post("/uploads/oncology_2026/draft", json={})
    wait(client)
    gone = {"name": "brand_trx", "label": "Onca TRx", "keep": False}
    res = client.post("/uploads/oncology_2026/approve", json={"metrics": [gone]})
    assert res.status_code == 400
    assert res.json()["detail"] == "Onca share is calculated from Onca TRx. Keep both, or remove both."
    both = [gone, {"name": "share", "label": "Onca share", "keep": False}]
    assert client.post("/uploads/oncology_2026/approve", json={"metrics": both}).status_code == 200


def test_your_own_definitions_skip_the_copilot_but_not_the_checks(make):
    client, model = make()
    send(client)
    res = client.post("/uploads/oncology_2026/approve", json={"layer_yaml": LAYER.replace("expr: trx}", "expr: trxx}")})
    assert res.status_code == 400 and "trxx" in res.json()["detail"]
    unsafe = LAYER.replace("expr: trx}", "expr: \"trx); DROP TABLE sales; --\"}")
    assert client.post("/uploads/oncology_2026/approve", json={"layer_yaml": unsafe}).status_code == 400
    assert client.post("/uploads/oncology_2026/approve", json={"layer_yaml": LAYER}).status_code == 200
    assert model.prompts == []                                                         # nothing was sent anywhere


def approved(client, yaml_text=LAYER):
    send(client)
    assert client.post("/uploads/oncology_2026/approve", json={"layer_yaml": yaml_text}).status_code == 200
    return "/datasets/oncology_2026/definitions"


def test_changing_definitions_builds_on_the_ones_in_use(make, tmp_path):
    client, model = make()
    url = approved(client)
    before = client.get(url).json()
    assert before["editable"] and [m["total"] for m in before["metrics"]] == ["200", "130", "65.0%"]
    assert before["metrics"][2]["tables"] == ["sales"]

    assert client.post(url, json={"metrics": [{"name": "trx", "label": "Scripts"}]}).status_code == 200
    after = client.post(url, json={"metrics": [{"name": "share", "label": "Our share", "description": "Ours of all."}]}).json()
    assert [m["label"] for m in after["metrics"]] == ["Scripts", "Onca TRx", "Our share"]          # both changes
    assert after["metrics"][2]["formula"] == "Onca TRx divided by Scripts"
    assert client.get("/datasets").json()[0]["examples"][0] == "What is Scripts by month?"         # in use at once
    assert client.get(url).json() == after and model.prompts == []

    again, _ = make()                                                                              # after a restart
    assert again.get(url).json()["metrics"] == after["metrics"]
    assert again.post(url, json={"metrics": [{"name": "share", "label": "x", "keep": False}]}).status_code == 200
    assert [m["label"] for m in again.get(url).json()["metrics"]] == ["Scripts", "Onca TRx"]
    assert sorted(p.name for p in (tmp_path / "oncology_2026").iterdir()) == ["files", "layer.yaml"]


@pytest.mark.parametrize("body, message", [
    ({"metrics": [{"name": "trx", "label": "TRx", "keep": False}]}, "calculated from TRx"),
    ({"layer_yaml": LAYER.replace("expr: trx}", "expr: trxx}")}, "trxx"),
    ({"layer_yaml": LAYER.replace("expr: trx}", 'expr: "trx); DROP TABLE sales; --"}')}, "don't fit the data"),
    ({"layer_yaml": "not: [a layer"}, "don't fit the data"),
])
def test_a_rejected_change_leaves_the_definitions_as_they_were(make, tmp_path, body, message):
    client, _ = make()
    url = approved(client)
    saved, before = (tmp_path / "oncology_2026" / "layer.yaml").read_bytes(), client.get(url).json()
    res = client.post(url, json=body)
    assert res.status_code == 400 and message in res.json()["detail"]
    assert client.get(url).json() == before and (tmp_path / "oncology_2026" / "layer.yaml").read_bytes() == saved


def test_an_old_setup_page_cannot_undo_later_changes(make):
    client, _ = make(drafted())
    send(client)
    client.post("/uploads/oncology_2026/draft", json={})
    wait(client)
    assert client.post("/uploads/oncology_2026/approve", json={}).status_code == 200
    url = "/datasets/oncology_2026/definitions"
    client.post(url, json={"metrics": [{"name": "trx", "label": "Scripts"}]})
    res = client.post("/uploads/oncology_2026/approve", json={})
    assert res.status_code == 400 and "already approved" in res.json()["detail"]
    assert client.get(url).json()["metrics"][0]["label"] == "Scripts"


def test_sample_definitions_can_be_read_but_not_changed(tmp_path):
    con = connect()
    (tmp_path / "market.xlsx").write_bytes(workbook())
    load_files([tmp_path / "market.xlsx"], con)
    layer = SemanticLayer.model_validate(yaml.safe_load(LAYER))
    client = TestClient(create_app([DatasetSource("sample", tmp_path / "x.yaml", lambda: ReadyAssistant(con, layer))]))
    body = client.get("/datasets/sample/definitions").json()
    assert body["editable"] is False and body["metrics"][0]["total"] == "200"
    assert client.post("/datasets/sample/definitions", json={"layer_yaml": LAYER}).status_code == 403
    assert client.get("/datasets/nope/definitions").status_code == 404
    assert client.post("/datasets/nope/definitions", json={}).status_code == 404


@pytest.mark.parametrize("typed, used", [("E2E test", "e2e_test"), ("2026 Q1", "2026_q1"), ("../..", "dataset")])
def test_names_stay_readable(make, typed, used):
    client, _ = make()
    assert send(client, ("a.csv", b"x,y\n1,2\n"), name=typed).json()["name"] == used
    assert client.get(f"/uploads/{used}").status_code == 200


@pytest.mark.parametrize("files, message", [
    ([("notes.pdf", b"x")], "Can't read notes.pdf"),
    ([("broken.xlsx", b"not a workbook")], "Couldn't read broken.xlsx"),
    ([("empty.csv", b"a,b\n")], "every sheet is empty"),
    ([("a.csv", b"x\n1\n"), ("A.csv", b"x\n1\n")], "same name"),
])
def test_files_it_cannot_use(make, tmp_path, files, message):
    client, _ = make()
    res = send(client, *files)
    assert res.status_code == 400 and message in res.json()["detail"]
    assert list(tmp_path.iterdir()) == []                                              # nothing left behind


def test_file_names_and_dataset_names_cannot_leave_the_folder(make, tmp_path):
    client, _ = make()
    body = send(client, ("../../evil.csv", b"x,y\n1,2\n"), name="../../evil").json()
    assert body["name"] == "evil" and (tmp_path / "evil" / "files" / "evil.csv").exists()
    assert send(client, ("evil.csv", b"x,y\n1,2\n"), name="evil").json()["name"] == "evil_2"   # never overwritten
    assert client.get("/uploads/..%2f..").status_code == 404 and client.get("/uploads/nope").status_code == 404


def test_other_sites_cannot_upload_or_read(make, tmp_path):
    client, _ = make()
    res = client.post("/uploads", files=[("files", ("a.csv", b"x\n1\n"))], headers={"origin": "https://evil.example"})
    assert res.status_code == 403 and list(tmp_path.iterdir()) == []                   # a plain form post: CORS won't stop it
    assert client.get("/datasets", headers={"host": "evil.example"}).status_code == 400   # DNS rebinding


def test_sheets_with_the_same_name_in_two_files_both_stay(tmp_path):
    for k, month in enumerate(("jan", "feb")):
        pd.DataFrame({"x": [k]}).to_excel(tmp_path / f"{month}.xlsx", sheet_name="Sheet1", index=False)
    con = connect()
    report = load_files([tmp_path / "jan.xlsx", tmp_path / "feb.xlsx"], con)
    assert report.table_names() == ["sheet1", "feb_sheet1"]
    assert con.execute("SELECT (SELECT x FROM sheet1), (SELECT x FROM feb_sheet1)").fetchone() == (0, 1)


def test_uploads_are_never_committed():
    assert "data/uploads/" in (Path(__file__).resolve().parents[1] / ".gitignore").read_text(encoding="utf-8")
