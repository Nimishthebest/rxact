"""HTTP API for the Ask screen (FastAPI). LOCAL ONLY until authentication and rate limits exist.

What goes in:   JSON requests from a browser UI (Lovable) or curl
What comes out: JSON: the answer, its route, and for every part the SQL, assumptions and result rows
Who calls it:   scripts/serve.py runs it on 127.0.0.1; tests use create_app() with stand-in assistants

Endpoints
  GET  /health      liveness check
  GET  /datasets    datasets that have data AND an approved semantic layer (drafts never appear)
  POST /ask         {dataset, question, analyst, history} -> AskResponse
  GET  /docs        interactive test page; /openapi.json is the spec a UI builder can read

Design choices
- A dataset is loaded on its first question and kept (loading Excel takes seconds; a question should not).
  Its DuckDB connection is hardened by the Assistant, as everywhere else.
- Requests run in FastAPI's thread pool; the Assistant uses a cursor per query, so parallel questions
  are fine (the evals already ask in parallel).
- Follow-ups: the browser sends the chat's earlier turns with each question (history). The server stores
  no chats, so nothing expires or leaks between users, and "New chat" is just an empty history.
- CORS: only Lovable's domains and localhost may call the API from a browser. Chrome also asks before a
  public site may reach localhost (Private Network Access); the reply allows it for those origins only.
- Errors: a failed question still returns 200 with status "failed" (that is an answer). An exception
  returns 500 with a short message; details go to the server log, never to the browser.
- The Anthropic key stays in the server's .env. Nothing in a response reveals it.

Not here yet: authentication, rate limits, file upload / copilot drafts.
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
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from pharmasql.llm.rewrite import MAX_TURNS, Turn

log = logging.getLogger("pharmasql.api")

MAX_ROWS_RETURNED = 500   # a table on screen; the answer text already covers every row
LOVABLE_ORIGINS = r"https://([a-z0-9-]+\.)*(lovable\.app|lovableproject\.com|lovable\.dev)"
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

    def assistant(self):
        with self._lock:                          # two first questions at once must not load twice
            if self._assistant is None:
                started = time.perf_counter()
                self._assistant = self.build()
                log.info("loaded dataset %s in %.1fs", self.name, time.perf_counter() - started)
            return self._assistant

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

    root = root or ROOT

    def builder(data_dir: Path, layer: Path):
        def build():
            from pharmasql.assistant import Assistant
            from pharmasql.config import chat_model

            return Assistant.from_files(sorted(data_dir.iterdir()), layer, chat_model("semantic_query"),
                                        chat_model("answer"), fallback_model=chat_model("sql_fallback"),
                                        analyst_model=chat_model("analyst"), rewrite_model=chat_model("rewrite"))
        return build

    return [DatasetSource(name, layer, builder(data_dir, layer)) for name, data_dir, layer in discover_datasets(root)]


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
    columns: list[str]
    rows: list[list[Any]]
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


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    return value


def to_response(dataset: str, answer, data_range: str, seconds: float) -> AskResponse:
    parts = [PartOut(question=p.question, role=p.role, purpose=p.purpose, source=p.source,
                     query=p.query.model_dump(mode="json", exclude_defaults=True) if p.query else None,
                     assumptions=p.assumptions, sql=p.sql, columns=p.result.columns,
                     rows=[[_jsonable(v) for v in row] for row in p.result.rows[:MAX_ROWS_RETURNED]],
                     total_rows=len(p.result.rows), truncated=len(p.result.rows) > MAX_ROWS_RETURNED)
             for p in answer.parts]
    a = answer.analysis
    analysis = AnalysisOut(ran=a.ran, suggested=a.suggested, triggers=a.triggers, reason=a.reason,
                           follow_ups=a.follow_ups, skipped=a.skipped, summary=a.describe())
    return AskResponse(dataset=dataset, question=answer.question, understood_as=answer.understood_as,
                       route=answer.route, status=answer.status, answer=answer.text,
                       suggestion=answer.suggestion, analysis=analysis, parts=parts,
                       data_range=data_range, seconds=round(seconds, 2))


# ---- the app ------------------------------------------------------------------------------------

def create_app(sources: list[DatasetSource] | None = None, extra_origins: list[str] | None = None) -> FastAPI:
    """sources: None = the datasets on disk with real models. extra_origins: more browser origins to allow."""
    if sources is None:
        from dotenv import load_dotenv

        from pharmasql.config import ROOT

        load_dotenv(ROOT / ".env")
        sources = default_sources()
    datasets = {s.name: s for s in sources}

    app = FastAPI(title="pharma-semantic-sql", version="0.1.0",
                  description="Governed text-to-SQL for pharma commercial data. Local only: no authentication yet.")
    origin_regex = f"^({LOVABLE_ORIGINS}|{LOCAL_ORIGINS})$"
    app.add_middleware(CORSMiddleware, allow_origin_regex=origin_regex, allow_origins=extra_origins or [],
                       allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

    allowed = re.compile(origin_regex)

    @app.middleware("http")
    async def private_network_access(request: Request, call_next):
        """Chrome's preflight before a public site (Lovable) calls localhost; only for allowed origins."""
        response = await call_next(request)
        origin = request.headers.get("origin", "")
        if request.headers.get("access-control-request-private-network") == "true" and \
                (allowed.match(origin) or origin in (extra_origins or [])):
            response.headers["Access-Control-Allow-Private-Network"] = "true"
        return response

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/datasets", response_model=list[DatasetOut])
    def list_datasets() -> list[DatasetOut]:
        from pharmasql.semantic import load_layer

        out = []
        for s in datasets.values():
            description = s.assistant().layer.description if s.loaded else load_layer(s.layer_path).description
            out.append(DatasetOut(name=s.name, description=" ".join(description.split()), loaded=s.loaded))
        return out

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
        return to_response(req.dataset, answer, assistant.data_range, time.perf_counter() - started)

    return app
