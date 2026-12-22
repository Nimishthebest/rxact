# Rxact

**Rx + exact. The compiler writes the SQL. GenAI is the backup.**

Ask about prescriptions, payers and rep calls in plain English, and get a number you can check. Upload Excel or CSV
files, approve what each metric means, then chat with your data.

![How a question becomes an answer: Claude Haiku reads it, the compiler builds the SQL when an approved metric covers it, Claude Sonnet writes the SQL when none does, and both go through the same read-only checks](docs/architecture.png)

## Why

One brand's market share for one quarter can be 18.2%, 37.2% or 49.8%. All three are correct: they count the whole
market, the drug class, or prescriptions new to a brand. An AI writing SQL on its own has to guess which one you meant,
and may guess differently next time. Here your team approves one definition, and the compiler uses it every time.

## How it works

1. **Claude Haiku reads the question.** It picks a metric, filters and dates from the approved list, and writes no SQL.
   Three readings run at once and the majority wins.
2. **Code picks the path.** If an approved metric covers the question, the compiler builds the SQL from its formula.
3. **Claude Sonnet is the backup.** When no metric fits, it writes the SQL, states its assumptions, and the answer is
   labelled.
4. **Code checks and runs it.** One read-only query, on a locked DuckDB database on your computer.
5. **You get** the insight in words, a chart, a table and the SQL behind it. If the data can't answer, it asks back or
   says no.

## Results

Tested on 50 questions about the diabetes sample data, one run each. 45 of them have a number to check:

| Right answers | GenAI SQL alone (Claude Sonnet) | Compiler, with GenAI as fallback | Gain in points |
|---|---|---|---|
| Everyday questions (24) | 79% | **100%** | +21 |
| Harder questions (21) | 62% | **67%** | +5 |
| **Overall accuracy (45)** | 71% | **84%** | **+13** |

**AI is an assistant to the analytics stack, not a replacement.**

The gain comes from definitions, not from better SQL. Asked for Glucavex market share in Q2 2026, AI on its own compared
it only with its own drug class and said 37.2%; the approved definition gives 18.2%. On harder questions the two are
nearly level.

The other 5 questions are unclear or can't be answered from the data; this system asked back or declined on 4 of them.

An answer counts only when the whole result matches the checked one, or when a question that needs it is asked back. The
same rules score both. All data here is synthetic; the system has not been tested on a company's live data. Questions
and answers: `evals/golden/diabetes.yaml`.

## Built with

Claude Haiku and Sonnet, LangGraph, LangChain, sqlglot, DuckDB, FastAPI, MLflow, React, TypeScript and Tailwind CSS.

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python scripts/generate_synthetic_data.py              # writes data/sample/{diabetes,immunology}
pytest -q
python scripts/run_eval.py --system baseline           # score the naive baseline; needs ANTHROPIC_API_KEY in .env
python scripts/run_eval.py --system semantic           # score the governed path (LLM -> SemanticQuery -> compiler)
python scripts/run_eval.py --system assistant          # whole pipeline: routing + SQL + answers graded by the judge
python scripts/ask.py --show-sql "What was Glucavex market share by region in Q2 2026?"
python scripts/run_eval.py --system assistant --golden evals/golden/immunology.yaml   # same pipeline, other dataset
python scripts/ask.py                                  # interactive chat: "What about Q1?" works; "new" starts over
python scripts/run_eval.py --system assistant --golden evals/golden/diabetes_followups.yaml   # chat follow-ups
python scripts/ask.py --dataset immunology "Dermavio market share by region in Q2 2026?"
python scripts/draft_layer.py --dataset immunology --compare semantic_layers/immunology.yaml   # copilot draft for review
cd web && npm install && npm run build && cd ..        # build the web page (Node.js 22+), once and after changes to web/
python scripts/serve.py                                # web page: open http://127.0.0.1:8000 (API docs at /docs); local only, no auth yet
mlflow ui                                              # compare runs in the "pharma-semantic-sql" experiment
```

## Layout

```
src/pharmasql/            the application
  ingest/excel.py         Excel/CSV -> DuckDB tables (one per sheet), names normalised
  ingest/profiler.py      describes tables: column roles, fact vs dimension, join candidates
  semantic/models.py      SemanticLayer: tables, joins, dimensions, measures, metrics
  semantic/query.py       SemanticQuery: what the LLM produces for each question
  semantic/values.py      value index from the data: real values, "did you mean", spelling variants
  llm/semantic_query.py   question -> Plan: Haiku interprets, code compiles and routes (semantic / decompose /
                          clarify / refuse / unsupported), one retry on compiler errors
  llm/rewrite.py          chat follow-ups: "What about Q1?" + earlier turns -> one complete question, shown to the
                          user as "Understood as"; complete questions pass through unchanged
  llm/answer.py           result table -> plain-English answer (numbers pre-formatted, assumptions stated)
  llm/fallback.py         SQL fallback: Sonnet writes SQL for questions outside the layer (schema + definitions + values)
  llm/analyst.py          analyst step: code triggers decide when; Sonnet proposes up to 2 follow-up questions
  llm/copilot.py          layer copilot: Sonnet drafts a semantic layer from the profile + open questions for a
                          person; code checks the draft against the data and sends problems back
  llm/suggest.py          setup page: Haiku finishes the sentence while a person describes their data (Tab accepts)
  guardrails.py           hardens DuckDB: no file / network / ATTACH / COPY access, locked against SQL
  assistant.py            LangGraph pipeline: rewrite -> plan -> run -> [analyst -> follow_up] -> answer, or a fixed reply
  api.py                  FastAPI: the web page at /, /health, /datasets, /ask (the browser sends the chat's earlier turns)
  display.py              what the page shows: column labels, cells formatted as in the answer, how a question was read
  semantic/issues.py      typed compiler problems (no_join_path, unknown_value) the router decides from
  compiler/compile.py     SemanticQuery + SemanticLayer -> SQL (joins, metric filters, multi-fact)
  compiler/windows.py     time windows: fixed dates, last N, YTD/QTD/MTD, previous period / last year
  baseline/naive.py       schema + question -> LLM -> SQL (no semantic layer); the bar to beat
  evals/compare.py        runs SQL read-only with a timeout; execution-accuracy result matching
  evals/runner.py         scores any question->SQL system on a golden set, logs to MLflow
  evals/judge.py          answer judge: grades answer text against golden key_facts, one verdict per fact
  evals/layer_compare.py  draft vs reviewed layer by meaning: same metric totals, same row groupings (names ignored)
  config.py               config/models.yaml job -> LangChain chat model
web/                      the web page in React, Tailwind and shadcn/ui: landing page and upload, definitions, chat
                          (`cd web && npm install && npm run build`; `npm run dev` while editing, with serve.py running;
                          `npm test` checks which charts a result may be shown as)
frontend/                 the earlier pages, used only when web/ isn't built: plain HTML, CSS and JavaScript, no build step (edit a file, refresh the page)
scripts/                  dev tools, NOT part of the app
  generate_synthetic_data.py
  run_eval.py             python scripts/run_eval.py --system baseline|semantic|full|assistant|gold [--model JOB|ID] [--only S01,H05]
  ask.py                  python scripts/ask.py "question" [--show-sql] [--dataset NAME]   (or no question: interactive)
  serve.py                python scripts/serve.py [--port 8000]   runs the web page and API on 127.0.0.1 only
  draft_layer.py          python scripts/draft_layer.py --dataset NAME [--context ...] [--compare LAYER]
                          -> semantic_layers/drafts/NAME.yaml (never used until a person saves it as NAME.yaml)
  synthdata/              market simulator + one exporter per dataset style
config/models.yaml        which Claude model does which job
semantic_layers/          one YAML per dataset: tables, joins, readable labels for codes, metric definitions
evals/golden/             golden question sets (question, expected path, gold SQL, key facts)
tests/                    pytest
docs/                     architecture image, and an animated page (open architecture.html in a browser)
```

## Synthetic datasets (fictional, end June 2026)

| Dataset | Files | Grain | Rx rows | What makes it hard |
|---|---|---|---|---|
| `diabetes` | 1 workbook, 7 sheets | weekly | ~49k | Y/N flags; two fact tables at different grains; formulary history with empty end dates |
| `immunology` | 4 xlsx + 2 csv | monthly | ~36k | cryptic names, codes and bands, a wide-format sheet, calls joined by brand name, Planned vs Submitted calls, 2099-12-31 end dates |

Both include a fictional US payer landscape (10 plans across Commercial, Medicare Part D,
Medicaid and Cash), formulary status that changes over time, dispensing channel and days supply.
Built-in signals: the promoted brand grows share, wins share on plans where it becomes Preferred,
varies by region, and responds to rep calls.

### One pipeline, any dataset

Nothing in the code is tied to one dataset. Adding a dataset needs only a semantic layer
(`semantic_layers/<name>.yaml`; `scripts/draft_layer.py` drafts one for a person to review) and, to measure it, a golden set (`evals/golden/<name>.yaml`
names its layer). The immunology layer translates the source's codes (RHEU, COMM, SPEC, F2F, ...)
into readable labels, so the model and the answers never see raw codes, and it counts only
Submitted calls.

Results on the immunology golden set (15 questions, 2 whole-pipeline runs, 3 votes): routing 100%,
SQL on the semantic path 12/12, answers graded 1.00 by the judge. The one fallback question
(formulary, "current" = 2099-12-31) gets a correct answer but is scored as a SQL mismatch,
because the model shows prior authorization as Yes/No and the gold query returns the 1/0 flag.
