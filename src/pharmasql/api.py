"""HTTP API for the Ask screen (FastAPI). LOCAL ONLY until authentication and rate limits exist.

What goes in:   JSON requests from the web page, another browser UI or curl
What comes out: JSON: the answer, its route, and for every part the SQL, assumptions and result rows
Who calls it:   frontend/ (the web page); scripts/serve.py runs both on 127.0.0.1; tests use create_app() with stand-in assistants

Endpoints
  GET  /health      liveness check
  GET  /datasets    datasets that have data AND an approved semantic layer (drafts never appear)
  POST /ask         {dataset, question, analyst, history} -> AskResponse
  POST /uploads                  files -> a new dataset, loaded and profiled (uploads.py)
  GET  /uploads/{name}           where it stands; the setup page polls this while definitions are drafted
  POST /uploads/{name}/draft     start the copilot {notes, answers}
  POST /uploads/{name}/suggest   {box, about, text} -> how the text being typed could go on
  POST /uploads/{name}/approve   {metrics: edits} or {layer_yaml}: check, save, open for questions
  GET  /datasets/{name}/definitions    the definitions in use: every metric, its formula and its total
  POST /datasets/{name}/definitions    change them, same body and checks as approve; uploaded datasets only
  GET  /            the web page (web/dist, then frontend/), same address as the API, so one command runs everything
  GET  /docs        interactive test page; /openapi.json is the spec a UI builder can read

Design choices
- A dataset is loaded on its first question and kept (loading Excel takes seconds; a question should not).
  Its DuckDB connection is hardened by the Assistant, as everywhere else.
- Requests run in FastAPI's thread pool; the Assistant uses a cursor per query, so parallel questions
  are fine (the evals already ask in parallel).
- Follow-ups: the browser sends the chat's earlier turns with each question (history). The server stores
  no chats, so nothing expires or leaks between users, and "New chat" is just an empty history.
- Only pages on this machine may call the API from a browser (plus --allow-origin). Uploaded data is
  private, so requests from any other site are refused, including plain form posts, which CORS alone
  would let through, and unknown Host names (DNS rebinding).
- Errors: a failed question still returns 200 with status "failed" (that is an answer). An exception
  returns 500 with a short message; details go to the server log, never to the browser.
- The Anthropic key stays in the server's .env. Nothing in a response reveals it.

Not here yet: authentication, rate limits.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from pharmasql.display import Column, Fact, describe_columns, example_questions, explain, format_cells, pretty_sql
from pharmasql.evals import QueryResult
from pharmasql.llm.answer import ranked_rows
from pharmasql.llm.rewrite import MAX_TURNS, Turn
from pharmasql.uploads import (MAX_BYTES, Definitions, MetricEdit, QuestionOut, SuggestRequest, UploadError, UploadOut,
                               Uploads, describe_layer, to_yaml)

log = logging.getLogger("pharmasql.api")

MAX_ROWS_RETURNED = 500   # a table on screen; the answer text already covers every row
LOCAL_ORIGINS = r"http://(localhost|127\.0\.0\.1)(:\d+)?"


# ---- datasets -----------------------------------------------------------------------------------

@dataclass
class DatasetSource:
    """A dataset the API can serve: its semantic layer, and how to build its Assistant."""

    name: str
    layer_path: Path
    build: Callable[[], Any]                      # -> Assistant (anything with .ask, .layer, .data_range)
    _assistant: Any = field(default=None, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _changing: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def assistant(self):
        with self._lock:                          # two first questions at once must not load twice
            if self._assistant is None:
                started = time.perf_counter()
                self._assistant = self.build()
                log.info("loaded dataset %s in %.1fs", self.name, time.perf_counter() - started)
            return self._assistant

    def change(self, make: Callable[[Any], Any]):
        """Swap in make(current assistant). One change at a time, so none is lost; questions keep running meanwhile."""
        with self._changing:
            new = make(self.assistant())
            self._assistant = new
            return new

    @property
    def loaded(self) -> bool:
        return self._assistant is not None


def discover_datasets(root: Path) -> list[tuple[str, Path, Path]]:
    """(name, data folder, layer) for every data/sample/<name> with a semantic_layers/<name>.yaml."""
    out = []
    for data_dir in sorted((root / "data" / "sample").glob("*")):
        layer = root / "semantic_layers" / f"{data_dir.name}.yaml"
        if data_dir.is_dir() and layer.exists():
            out.append((data_dir.name, data_dir, layer))
    return out


def default_sources(root: Path | None = None) -> list[DatasetSource]:
    """The datasets on disk, each with the models from config/models.yaml (built on first question)."""
    from pharmasql.config import ROOT

    return [source_on_disk(*found) for found in discover_datasets(root or ROOT)]


def build_assistant(con, layer):
    """An Assistant on data that is already loaded, with the models from config/models.yaml."""
    from pharmasql.assistant import Assistant
    from pharmasql.config import chat_model

    return Assistant(con, layer, chat_model("semantic_query"), chat_model("answer"),
                     fallback_model=chat_model("sql_fallback"), analyst_model=chat_model("analyst"),
                     rewrite_model=chat_model("rewrite"))


def source_on_disk(name: str, data_dir: Path, layer_path: Path) -> DatasetSource:
    def build():
        from pharmasql.ingest import connect, load_files
        from pharmasql.semantic import load_layer

        con = connect()
        load_files(sorted(data_dir.iterdir()), con)
        return build_assistant(con, load_layer(layer_path))
    return DatasetSource(name, layer_path, build)


def default_uploads() -> Uploads:
    from pharmasql.config import ROOT, chat_model
    from pharmasql.llm.copilot import Copilot
    from pharmasql.llm.suggest import Suggester

    return Uploads(ROOT / "data" / "uploads", lambda: Copilot(chat_model("copilot", max_tokens=32_000)), build_assistant,
                   # one model for all, so its connection stays open; a late suggestion is worthless: no thinking, no retries
                   cache(lambda: Suggester(chat_model("suggest", max_tokens=400, timeout=8, max_retries=0,
                                                      thinking={"type": "disabled"}))))


# ---- request / response -------------------------------------------------------------------------

class AskRequest(BaseModel):
    dataset: str = Field("diabetes", examples=["diabetes"])
    question: str = Field(min_length=1, max_length=1000, examples=["What was Glucavex market share by region in Q2 2026?"])
    analyst: bool = Field(False, description="Analyst mode: may add up to 2 supporting follow-up questions")
    history: list[Turn] = Field([], description="Earlier turns of this chat on the same dataset, oldest first; only "
                                                f"the last {MAX_TURNS} are used. Empty = new chat")


class PartOut(BaseModel):
    question: str
    role: str = Field(description="main, or supporting (added by analyst mode)")
    purpose: str | None = Field(None, description="supporting parts: what they add")
    source: str = Field(description="semantic (governed metrics) or fallback (SQL written by the model)")
    query: dict | None = Field(None, description="the structured query, when the semantic path built the SQL")
    assumptions: list[str] = []
    sql: str
    explain: list[Fact] = Field([], description="how the question was read: measure, split, filters, period")
    columns: list[str]
    headers: list[Column] = Field(description="one per column: readable label, kind, and whether it is a measure")
    rows: list[list[Any]] = Field(description="raw values; a ranking is sorted highest first")
    cells: list[list[str]] = Field(description="the same rows as text, formatted exactly as in the answer")
    total_rows: int
    truncated: bool = Field(description=f"true when only the first {MAX_ROWS_RETURNED} rows are returned")


class AnalysisOut(BaseModel):
    ran: bool
    suggested: bool
    triggers: list[str]
    reason: str | None
    follow_ups: list[str]
    skipped: list[str]
    summary: str


class AskResponse(BaseModel):
    dataset: str
    question: str = Field(description="as the user typed it")
    understood_as: str | None = Field(None, description="follow-ups: the complete question that was answered")
    route: str = Field(description="semantic, decompose, fallback, clarify, refuse, unsupported or failed")
    status: str = Field(description="answered, clarify, refuse, unsupported or failed")
    answer: str
    suggestion: str | None = Field(None, description="offer to rerun with analyst mode (decided by code)")
    analysis: AnalysisOut
    parts: list[PartOut]
    data_range: str
    seconds: float


class DatasetOut(BaseModel):
    name: str
    description: str
    loaded: bool
    uploaded: bool = Field(False, description="added by the person, not one of the sample datasets")
    examples: list[str] = Field([], description="questions to start with, built from the layer's own names")


class DraftRequest(BaseModel):
    notes: str = Field("", max_length=4000, description="anything the files can't say, e.g. which brand is ours")
    answers: list[QuestionOut] = Field([], description="open questions with the person's answer in `assumed`")


class ApproveRequest(BaseModel):
    metrics: list[MetricEdit] = []
    layer_yaml: str | None = Field(None, max_length=400_000, description="a complete semantic layer instead of edits")


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    return value


def _part(p, layer) -> PartOut:
    result = p.shown or p.result
    rows, _ = ranked_rows(result, p.query)                  # the order the answer lists them in
    kept = QueryResult(columns=result.columns, rows=rows[:MAX_ROWS_RETURNED])
    headers = describe_columns(result, p.query, layer)      # from every row, so a cut never changes a format
    return PartOut(question=p.question, role=p.role, purpose=p.purpose, source=p.source,
                   query=p.query.model_dump(mode="json", exclude_defaults=True) if p.query else None,
                   assumptions=p.assumptions, sql=p.sql if p.query else pretty_sql(p.sql), explain=explain(p.query, layer) if p.query else [],
                   columns=result.columns, headers=headers, cells=format_cells(kept, headers, p.query),
                   rows=[[_jsonable(v) for v in row] for row in kept.rows],
                   total_rows=len(rows), truncated=len(rows) > MAX_ROWS_RETURNED)


def to_response(dataset: str, answer, assistant, seconds: float) -> AskResponse:
    parts = [_part(p, assistant.layer) for p in answer.parts]
    a = answer.analysis
    analysis = AnalysisOut(ran=a.ran, suggested=a.suggested, triggers=a.triggers, reason=a.reason,
                           follow_ups=a.follow_ups, skipped=a.skipped, summary=a.describe())
    return AskResponse(dataset=dataset, question=answer.question, understood_as=answer.understood_as,
                       route=answer.route, status=answer.status, answer=answer.text,
                       suggestion=answer.suggestion, analysis=analysis, parts=parts,
                       data_range=assistant.data_range, seconds=round(seconds, 2))


class Page(StaticFiles):
    """The web page's files, from the first folder that has them.
    no-cache = the browser checks for a newer file each time (cheap, local)."""

    def __init__(self, folders: list[Path]):
        super().__init__(directory=folders[0], html=True)
        self.all_directories = folders

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


# ---- the app ------------------------------------------------------------------------------------

def create_app(sources: list[DatasetSource] | None = None, extra_origins: list[str] | None = None,
               uploads: Uploads | None = None) -> FastAPI:
    """sources: None = the datasets on disk with real models. extra_origins: more browser origins to allow.
    uploads: where people's own datasets live (sources given without uploads = no upload flow)."""
    if sources is None:
        from dotenv import load_dotenv

        from pharmasql.config import ROOT

        load_dotenv(ROOT / ".env")
        sources = default_sources()
        uploads = uploads or default_uploads()
    datasets = {s.name: s for s in sources}
    own: set[str] = set()                                    # names of uploaded datasets
    for found in uploads.approved() if uploads else []:
        own.add(found[0])
        datasets[found[0]] = source_on_disk(*found)

    app = FastAPI(title="pharma-semantic-sql", version="0.1.0",
                  description="Governed text-to-SQL for pharma commercial data. Local only: no authentication yet.")
    origin_regex = f"^{LOCAL_ORIGINS}$"
    app.add_middleware(CORSMiddleware, allow_origin_regex=origin_regex, allow_origins=extra_origins or [],
                       allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

    allowed = re.compile(origin_regex)

    @app.middleware("http")
    async def own_pages_only(request: Request, call_next):
        """Refuse other sites' requests outright (CORS only hides the reply; the request would still run),
        and answer Chrome's private-network preflight for an origin added with --allow-origin."""
        origin = request.headers.get("origin")
        if origin is not None and not allowed.match(origin) and origin not in (extra_origins or []):
            return JSONResponse({"detail": "This page may not use the API."}, 403)
        response = await call_next(request)
        if request.headers.get("access-control-request-private-network") == "true":
            response.headers["Access-Control-Allow-Private-Network"] = "true"
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/datasets", response_model=list[DatasetOut])
    def list_datasets() -> list[DatasetOut]:
        from pharmasql.semantic import load_layer

        out = []
        for s in list(datasets.values()):
            layer = s.assistant().layer if s.loaded else load_layer(s.layer_path)
            out.append(DatasetOut(name=s.name, description=" ".join(layer.description.split()), loaded=s.loaded,
                                  uploaded=s.name in own, examples=example_questions(layer)))
        return out

    def definitions_of(name: str, assistant) -> Definitions:
        metrics, dimensions = describe_layer(assistant.con, assistant.layer)
        return Definitions(editable=name in own, metrics=metrics, dimensions=dimensions,
                           layer_yaml=to_yaml(assistant.layer.model_dump(mode="json", exclude_defaults=True)))

    @app.get("/datasets/{name}/definitions", response_model=Definitions)
    def definitions(name: str) -> Definitions:
        if name not in datasets:
            raise HTTPException(404, f"There is no dataset called '{name}'.")
        try:
            return definitions_of(name, datasets[name].assistant())
        except Exception:  # noqa: BLE001 - full details in the server log only
            log.exception("reading definitions failed (%s)", name)
            raise HTTPException(500, "Reading the definitions hit an internal error; see the server log.") from None

    @app.post("/datasets/{name}/definitions", response_model=Definitions)
    def change_definitions(name: str, req: ApproveRequest) -> Definitions:
        if name not in datasets:
            raise HTTPException(404, f"There is no dataset called '{name}'.")
        if name not in own:                                  # the evals are scored against these files
            raise HTTPException(403, "This is a sample dataset, so its definitions can't be changed.")
        try:
            return definitions_of(name, datasets[name].change(
                lambda current: uploads.change(name, current, req.metrics, req.layer_yaml)))
        except UploadError as e:
            raise HTTPException(400, str(e)) from None
        except Exception:  # noqa: BLE001 - full details in the server log only
            log.exception("changing definitions failed (%s)", name)
            raise HTTPException(500, "Saving the definitions hit an internal error; see the server log.") from None

    @app.post("/ask", response_model=AskResponse)
    def ask(req: AskRequest) -> AskResponse:  # sync: runs in the thread pool, the event loop stays free
        source = datasets.get(req.dataset)
        if source is None:
            raise HTTPException(404, f"unknown dataset '{req.dataset}'; available: {sorted(datasets)}")
        started = time.perf_counter()
        try:
            assistant = source.assistant()
            answer = assistant.ask(req.question.strip(), analyst=req.analyst, history=req.history)
        except Exception:  # noqa: BLE001 - full details in the server log only
            log.exception("ask failed (dataset=%s)", req.dataset)
            raise HTTPException(500, "The assistant hit an internal error; see the server log.") from None
        return to_response(req.dataset, answer, assistant, time.perf_counter() - started)

    if uploads is not None:
        def find(name: str):
            up = uploads.get(name)
            if up is None:
                raise HTTPException(404, f"There is no uploaded dataset called '{name}'.")
            return up

        @app.post("/uploads", response_model=UploadOut, status_code=201)
        def upload(files: list[UploadFile] = File(), name: str = Form("", max_length=80)) -> UploadOut:
            if sum(f.size or 0 for f in files) > MAX_BYTES:      # before reading them into memory
                raise HTTPException(413, f"These files are over {MAX_BYTES // 1024 // 1024} MB together.")
            try:
                return uploads.create(name, [(f.filename or "file", f.file.read()) for f in files], set(datasets)).out()
            except UploadError as e:
                raise HTTPException(400, str(e)) from None

        @app.get("/uploads/{name}", response_model=UploadOut)
        def upload_state(name: str) -> UploadOut:
            return find(name).out()

        @app.post("/uploads/{name}/draft", response_model=UploadOut, status_code=202)
        def draft(name: str, req: DraftRequest) -> UploadOut:
            up = find(name)
            try:
                uploads.start_draft(up, req.notes, req.answers)
            except UploadError as e:
                raise HTTPException(409, str(e)) from None
            return up.out()

        @app.post("/uploads/{name}/suggest")
        def suggest(name: str, req: SuggestRequest) -> dict[str, str]:
            return {"text": uploads.suggest(find(name), req)}

        @app.post("/uploads/{name}/approve", response_model=UploadOut)
        def approve(name: str, req: ApproveRequest) -> UploadOut:
            up = find(name)
            try:
                assistant = uploads.approve(up, req.metrics, req.layer_yaml)
            except UploadError as e:
                raise HTTPException(400, str(e)) from None
            except Exception:  # noqa: BLE001 - full details in the server log only
                log.exception("approve failed (%s)", name)
                raise HTTPException(500, "Saving the definitions hit an internal error; see the server log.") from None
            source = source_on_disk(name, up.folder / "files", up.folder / "layer.yaml")
            source._assistant = assistant                        # already loaded: the first question is quick
            own.add(name)
            datasets[name] = source
            return up.out()

    from pharmasql.config import ROOT as PROJECT

    # web/dist is the React app (cd web && npm run build). Pages not rebuilt there yet, and the landing page
    # when it hasn't been built, come from frontend/.
    folders = [f for f in (PROJECT / "web" / "dist", PROJECT / "frontend") if f.is_dir()]
    if folders:
        app.mount("/", Page(folders))                       # last: the routes above win
    return app
