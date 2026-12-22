"""A person's own dataset: files in, definitions drafted and checked, then ready to ask about.

What goes in:   Excel / CSV files, notes, then the person's edits to the drafted definitions
What comes out: a dataset the API can answer questions from
Who calls it:   the API (/uploads/...), for the setup page

Steps: create (files are loaded and profiled) -> start_draft (the copilot, in the background, about a
minute) -> review (the person sees every metric, its formula and its total) -> approve (edits applied,
checked against the data, saved). Nothing can be asked about a dataset before approve. After that, change
edits the definitions in use, with the same checks; a rejected change leaves them as they were.

Everything about one dataset lives in data/uploads/<name>/ (gitignored): files/, draft.json, layer.yaml.
So it survives a restart, and deleting the folder removes the dataset completely.

What leaves the machine: drafting sends column names, value ranges and frequent values of short columns
to the model (see copilot.py), never whole rows. Suggestions while typing send the same, plus the text
being typed. Approving sends nothing.
"""

from __future__ import annotations

import logging
import re
import shutil
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import duckdb
import yaml
from pydantic import BaseModel, Field

from pharmasql.compiler import compile_query
from pharmasql.display import humanize, metric_formula
from pharmasql.guardrails import harden_connection
from pharmasql.ingest import LoadReport, connect, load_files, profile_dataset
from pharmasql.ingest.profiler import DatasetProfile
from pharmasql.llm.answer import format_value
from pharmasql.llm.copilot import Copilot, DraftResult, check_draft, describe_profile
from pharmasql.llm.suggest import Suggester
from pharmasql.semantic import SemanticLayer, SemanticQuery

log = logging.getLogger("pharmasql.uploads")

FILE_TYPES = (".xlsx", ".xlsm", ".csv")
MAX_FILES = 20
MAX_BYTES = 100 * 1024 * 1024

Status = Literal["uploaded", "drafting", "review", "failed", "approved"]


class UploadError(ValueError):
    """Something the person can fix; the message is shown to them."""


# ---- what the setup page sees -------------------------------------------------------------------

class ColumnOut(BaseModel):
    name: str = Field(description="as written in the file")
    role: str
    examples: list[str] = []


class TableOut(BaseModel):
    name: str
    source: str
    rows: int
    columns: list[ColumnOut]
    notes: list[str] = []


class MetricOut(BaseModel):
    name: str
    label: str
    description: str
    formula: str = Field(description="how it is calculated, in words")
    total: str | None = Field(description="its value over all the data, a quick sanity check; None = it did not run")
    tables: list[str] = Field([], description="the tables its numbers come from")


class DimensionOut(BaseModel):
    label: str
    description: str
    values: list[str] = []


class QuestionOut(BaseModel):
    topic: str
    question: str
    assumed: str
    other_answers: list[str] = []


class Review(BaseModel):
    metrics: list[MetricOut]
    dimensions: list[DimensionOut]
    questions: list[QuestionOut]
    left_out: list[str]
    problems: list[str]
    warnings: list[str]
    layer_yaml: str


class UploadOut(BaseModel):
    name: str
    status: Status
    step: str = Field("", description="drafting only: what is happening right now")
    error: str | None = None
    tables: list[TableOut] = []
    joins: list[str] = Field([], description="links found between tables")
    review: Review | None = None


class MetricEdit(BaseModel):
    name: str
    label: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=600)
    keep: bool = True


class SuggestRequest(BaseModel):
    """The text being typed in one box of the setup page."""

    box: Literal["notes", "meaning", "answer"]
    about: str = Field("", max_length=600, description="meaning: the metric's name; answer: the question")
    text: str = Field(max_length=4000)


# ---- one dataset --------------------------------------------------------------------------------

@dataclass
class Upload:
    name: str
    folder: Path
    con: duckdb.DuckDBPyConnection
    report: LoadReport
    profile: DatasetProfile
    status: Status = "uploaded"
    step: str = ""
    error: str | None = None
    draft: DraftResult | None = None
    review: Review | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)

    def out(self) -> UploadOut:
        sources = {t.table: t for t in self.report.tables}
        tables = []
        for t in self.profile.tables:
            src = sources[t.name]
            tables.append(TableOut(
                name=t.name, rows=t.rows, notes=t.notes,
                source=src.source_file + (f", sheet {src.source_sheet}" if src.source_sheet else ""),
                columns=[ColumnOut(name=src.columns.get(c.name, c.name), role=c.role, examples=c.sample_values[:4])
                         for c in t.columns]))
        joins = [f"{j.left}.{j.left_column} matches {j.right}.{j.right_column}" for j in self.profile.joins]
        return UploadOut(name=self.name, status=self.status, step=self.step, error=self.error, tables=tables,
                         joins=joins, review=self.review if self.status == "review" else None)


class Definitions(BaseModel):
    """What the chat shows of a dataset in use."""

    editable: bool = Field(description="false for the sample datasets")
    metrics: list[MetricOut]
    dimensions: list[DimensionOut]
    layer_yaml: str


def to_yaml(data: dict) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=110)


def describe_layer(con: duckdb.DuckDBPyConnection, layer: SemanticLayer) -> tuple[list[MetricOut], list[DimensionOut]]:
    """Every metric with its formula in words and its total, and every way to split it."""
    metrics = []
    for m in layer.metrics:
        try:
            sql = compile_query(SemanticQuery(metrics=[m.name]), layer, pretty=False)
            total = format_value(con.cursor().execute(sql).fetchone()[0], m.format == "percent")
        except Exception:  # noqa: BLE001 - a draft lists it in its problems
            total = None
        metrics.append(MetricOut(name=m.name, label=m.label or humanize(m.name), total=total,
                                 description=" ".join(m.description.split()), formula=metric_formula(m, layer),
                                 tables=sorted({layer.measure(x).table for x in layer.base_measures(m.name)})))
    dimensions = [DimensionOut(label=humanize(d.name), description=" ".join(d.description.split()),
                               values=[str(v) for v in d.sample_values[:8]]) for d in layer.dimensions]
    return metrics, dimensions


def build_review(con: duckdb.DuckDBPyConnection, draft: DraftResult) -> Review:
    metrics, dimensions = describe_layer(con, draft.layer)
    return Review(metrics=metrics, dimensions=dimensions, left_out=draft.left_out, problems=draft.problems,
                  questions=[QuestionOut(**q.model_dump()) for q in draft.open_questions],
                  warnings=draft.warnings, layer_yaml=draft.layer_yaml)


def apply_edits(layer: SemanticLayer, edits: list[MetricEdit]) -> str:
    """The layer as YAML with the person's names, meanings and removals. Formulas are never touched here."""
    data = layer.model_dump(mode="json", exclude_defaults=True)
    labels = {m.name: m.label or humanize(m.name) for m in layer.metrics}
    by_name = {e.name: e for e in edits}
    dropped = {e.name for e in edits if not e.keep}
    kept = []
    for m in data["metrics"]:
        if m["name"] in dropped:
            continue
        if edit := by_name.get(m["name"]):
            m["label"], m["description"] = edit.label.strip(), edit.description.strip()
        needs = [m.get("numerator"), m.get("denominator"), *(m.get("metrics") or [])]
        if missing := [labels[n] for n in needs if n in dropped]:
            raise UploadError(f"{m.get('label') or m['name']} is calculated from {' and '.join(missing)}. "
                              f"Keep both, or remove both.")
        kept.append(m)
    if not kept:
        raise UploadError("Keep at least one metric: questions are answered from them.")
    data["metrics"] = kept
    return to_yaml(data)


# ---- all uploaded datasets ----------------------------------------------------------------------

class Uploads:
    def __init__(self, root: Path, copilot: Callable[[], Copilot],
                 assistant: Callable[[duckdb.DuckDBPyConnection, SemanticLayer], Any],
                 suggester: Callable[[], Suggester] | None = None):
        """root: the folder holding one folder per dataset. The others are built when first needed."""
        self.root, self.copilot, self.assistant, self.suggester = root, copilot, assistant, suggester
        self._open: dict[str, Upload] = {}
        self._lock = threading.Lock()

    # -- files

    def create(self, name: str, files: list[tuple[str, bytes]], taken: set[str]) -> Upload:
        """Save, load and profile the files. Nothing stays on disk if they can't be read."""
        files = [(re.sub(r"[^\w.\- ]", "_", Path(n.replace("\\", "/")).name), data) for n, data in files]
        if not files:
            raise UploadError("Choose at least one Excel or CSV file.")
        if len(files) > MAX_FILES:
            raise UploadError(f"That's {len(files)} files; the most at once is {MAX_FILES}.")
        if bad := [n for n, _ in files if Path(n).suffix.lower() not in FILE_TYPES]:
            raise UploadError(f"Can't read {', '.join(bad)}. Use .xlsx, .xlsm or .csv files.")
        if sum(len(d) for _, d in files) > MAX_BYTES:
            raise UploadError(f"These files are over {MAX_BYTES // 1024 // 1024} MB together. "
                              f"Split them or trim old periods.")
        if len({n.lower() for n, _ in files}) < len(files):
            raise UploadError("Two files have the same name. Rename one of them.")

        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.root / f".incoming-{uuid.uuid4().hex}"
        try:
            (tmp / "files").mkdir(parents=True)
            for n, data in files:
                (tmp / "files" / n).write_bytes(data)
            loaded = self._load(tmp / "files")
            with self._lock:
                base = re.sub(r"[^a-z0-9]+", "_", (name or Path(files[0][0]).stem).lower())[:40].strip("_") or "dataset"
                final, k = base, 2
                while final in taken or (self.root / final).exists():
                    final, k = f"{base}_{k}", k + 1
                tmp.rename(self.root / final)
                up = Upload(final, self.root / final, *loaded)
                self._open[final] = up
            return up
        finally:
            shutil.rmtree(tmp, ignore_errors=True)      # gone already when the rename worked

    @staticmethod
    def _load(folder: Path) -> tuple[duckdb.DuckDBPyConnection, LoadReport, DatasetProfile]:
        con = connect()
        tables = []
        for path in sorted(folder.iterdir()):
            try:
                tables += load_files([path], con, taken={t.table for t in tables}).tables
            except Exception as e:  # noqa: BLE001 - a broken file is the person's to fix, whatever broke
                log.warning("could not read %s: %s", path.name, e)
                raise UploadError(f"Couldn't read {path.name}. Check that it opens in Excel and isn't "
                                  f"password-protected; CSV files should be saved as UTF-8.") from e
        if not tables:
            raise UploadError("No tables found: every sheet is empty.")
        profile = profile_dataset(con, [t.table for t in tables])
        harden_connection(con)          # from here on, model-written SQL may run on it
        return con, LoadReport(tables=tables), profile

    def get(self, name: str) -> Upload | None:
        """An upload by name; after a restart it is loaded again from its folder."""
        with self._lock:
            if name in self._open:
                return self._open[name]
            if not re.fullmatch(r"[a-z0-9_]+", name) or not (self.root / name / "files").is_dir():
                return None
            folder = self.root / name
            up = Upload(name, folder, *self._load(folder / "files"))
            if (folder / "layer.yaml").exists():
                up.status = "approved"
            elif (folder / "draft.json").exists():
                up.draft = DraftResult.model_validate_json((folder / "draft.json").read_text(encoding="utf-8"))
                up.review, up.status = build_review(up.con, up.draft), "review"
            self._open[name] = up
            return up

    # -- definitions

    def start_draft(self, up: Upload, notes: str = "", answers: list[QuestionOut] | None = None) -> None:
        """Draft in the background. answers: open questions, with `assumed` holding the person's answer."""
        with up.lock:
            if up.status == "drafting":
                raise UploadError("The definitions are already being drafted.")
            if up.status == "approved":
                raise UploadError("This dataset is already approved.")
            context = notes.strip()
            if answers and up.draft:
                context += ("\n\nThe person answered your open questions. Build the draft on these answers and do "
                            "not ask them again:\n"
                            + "\n".join(f"- [{a.topic}] {a.question} ANSWER: {a.assumed}" for a in answers)
                            + f"\n\nYour previous draft; change only what the answers require:\n{up.draft.layer_yaml}")
            up.status, up.step, up.error = "drafting", "Reading your columns", None
        threading.Thread(target=self._draft, args=(up, context), daemon=True).start()

    def _draft(self, up: Upload, context: str) -> None:
        def step(text: str) -> None:
            up.step = text

        try:
            res = self.copilot().draft(up.con, up.profile, up.report, context, on_step=step)
            if res.layer is None:
                raise RuntimeError(f"no usable draft: {res.problems}")
            review = build_review(up.con, res)
            (up.folder / "draft.json").write_text(res.model_dump_json(), encoding="utf-8")
            up.draft, up.review, up.status = res, review, "review"
        except Exception:  # noqa: BLE001 - details in the log only
            log.exception("drafting failed (%s)", up.name)
            if up.review:                # a failed redraft keeps the earlier one
                up.error = "Updating the definitions didn't work, so these are the earlier ones."
                up.status = "review"
            else:
                up.error = "Drafting the definitions didn't work. Try again; the server log has the details."
                up.status = "failed"

    def suggest(self, up: Upload, req: SuggestRequest) -> str:
        """How the text being typed could go on. "" when there is nothing to suggest, or when it fails:
        the page works the same without it."""
        if self.suggester is None:
            return ""
        purpose = "Notes about the data: anything the files don't say"
        if req.box == "answer":
            purpose = f"The answer to this question about the data: {req.about}"
        elif req.box == "meaning":
            metric = next((m for m in up.review.metrics if m.name == req.about), None) if up.review else None
            if metric is None:
                return ""
            formula = metric.formula
            for t in metric.tables:                          # the meaning is for people, who don't know the tables
                formula = formula.replace(f" in {t}", "")
            purpose = f"What the metric '{metric.label}' means. It is calculated as: {formula}"
        try:
            return self.suggester().suggest(describe_profile(up.profile, up.report), purpose, req.text)
        except Exception as e:  # noqa: BLE001 - never worth an error on the page
            log.warning("no suggestion (%s): %s", up.name, type(e).__name__)
            return ""

    def approve(self, up: Upload, edits: list[MetricEdit], layer_yaml: str | None = None) -> Any:
        """Apply the edits (or take the person's own YAML), check it against the data, save it.
        Returns the ready Assistant."""
        with up.lock:
            if up.status == "drafting":
                raise UploadError("Wait for the draft to finish first.")
            if up.status == "approved":          # an old setup tab must not undo changes made since
                raise UploadError("This dataset is already approved. Change its definitions from the chat.")
            if layer_yaml is None:
                if up.draft is None:
                    raise UploadError("There are no definitions to approve yet.")
                layer_yaml = apply_edits(up.draft.layer, edits)
            assistant = self._save(up.name, up.con, layer_yaml)
            up.status = "approved"
            return assistant

    def change(self, name: str, current: Any, edits: list[MetricEdit], layer_yaml: str | None = None) -> Any:
        """Change the definitions in use. current: the Assistant answering now; it stays valid if this fails."""
        return self._save(name, current.con, layer_yaml if layer_yaml is not None else apply_edits(current.layer, edits))

    def _save(self, name: str, con: duckdb.DuckDBPyConnection, layer_yaml: str) -> Any:
        """Check definitions against the data, then write them. Returns the Assistant that uses them."""
        layer, problems, _ = check_draft(con, layer_yaml)
        if problems:
            raise UploadError("These definitions don't fit the data yet:\n" + "\n".join(f"- {p}" for p in problems[:10]))
        assistant = self.assistant(con, layer)
        path = self.root / name / "layer.yaml"
        new = path.with_suffix(".tmp")               # swapped in whole: a crash never leaves half a file
        new.write_text(to_yaml(layer.model_dump(mode="json", exclude_defaults=True)), encoding="utf-8")
        new.replace(path)
        return assistant

    def approved(self) -> list[tuple[str, Path, Path]]:
        """(name, files folder, layer) for every approved upload on disk."""
        return [(p.parent.name, p.parent / "files", p) for p in sorted(self.root.glob("*/layer.yaml"))]
