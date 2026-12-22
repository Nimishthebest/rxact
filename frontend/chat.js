// The Ask screen: pick a dataset, ask, follow up, check how an answer was worked out.
//
// - One chat per dataset. The server stores no chats: each question is sent with the last few turns.
// - Everything from the server (answers, table cells, SQL) is added as text, never as HTML.
// - Numbers are shown exactly as the server formatted them; this file does no maths on results
//   except the length of a bar.

import { el, post, title, call } from "./shared.js";

const MAX_TURNS = 5;          // earlier turns sent with a question (the server uses the last 5)
const FIRST_ROWS = 10;        // rows shown before "Show all"
const STORE = "pharmasql-chats";   // sessionStorage: survives a refresh, gone when the tab closes

// Starting points for the sample datasets, from the golden question sets. Uploaded ones get theirs from the server.
const EXAMPLES = {
  diabetes: [
    "What is Glucavex market share by region in Q2 2026?",
    "Show monthly Glucavex market share for 2025.",
    "Which are the top 5 territories by Glucavex TRx in Q2 2026?",
    "How did Glucavex TRx in Q2 2026 compare with Q1 2026?",
  ],
  immunology: [
    "What is Dermavio market share by region in Q2 2026?",
    "Show monthly Dermavio NBRx for the first half of 2026.",
    "What was Dermavio TRx by payer channel in 2025?",
    "How many calls were made in Q1 2026, by call channel?",
  ],
};

const $ = (id) => document.getElementById(id);
const log = $("log"), input = $("question"), send = $("send"), analyst = $("analyst");

const state = { datasets: [], current: null, chats: {} };   // chats: dataset name -> [turn]
const chat = () => (state.chats[state.current] ??= []);
const busy = () => chat().find((t) => t.pending);

const say = (text) => { $("status").textContent = text; };

// ---- talking to the server ---------------------------------------------------------------------

/** Ask (or ask again) the question of one turn, with the turns before it as context. */
async function run(turn, withAnalyst = turn.analyst) {
  const name = state.current, turns = chat();
  const history = turns.slice(0, turns.indexOf(turn)).filter((t) => t.reply).slice(-MAX_TURNS)
    .map(({ reply }) => ({ question: reply.question, understood_as: reply.understood_as, answer: reply.answer }));
  const dataset = state.datasets.find((d) => d.name === name);
  const stop = new AbortController();
  Object.assign(turn, { pending: true, error: null, started: Date.now(), loading: !dataset.loaded, stop });
  refresh(turn);
  say("Working on your question");
  try {
    turn.reply = await post("/ask", { dataset: name, question: turn.question, analyst: withAnalyst, history },
      { signal: stop.signal });
    turn.analyst = withAnalyst;
    dataset.loaded = true;
    say("Answer ready");
  } catch (e) {
    turn.error = e.name === "AbortError" ? "Stopped." : e.message;
    say(turn.error);
  }
  turn.pending = false;
  save();
  if (state.chats[name]?.includes(turn) && name === state.current) refresh(turn);
}

// ---- keeping the chats across a refresh --------------------------------------------------------

function save() {
  const chats = Object.fromEntries(Object.entries(state.chats).map(([name, turns]) => [name,
    turns.filter((t) => t.reply).map(({ question, analyst, reply }) => ({ question, analyst, reply }))]));
  try {
    sessionStorage.setItem(STORE, JSON.stringify({ current: state.current, chats }));
  } catch { /* storage full or blocked: the chat still works, it just won't survive a refresh */ }
}

function restore() {
  try {
    return JSON.parse(sessionStorage.getItem(STORE)) ?? {};
  } catch {
    return {};
  }
}

// ---- an answer's text: paragraphs, "- " lists and **bold**, nothing else -----------------------

const inline = (text) => text.split(/\*\*(.+?)\*\*/g).map((s, i) => (i % 2 ? el("b", {}, s) : s));

/** The first sentence is set larger; a long first paragraph continues below it at normal size. */
function splitLead(text) {
  const first = text.match(/^.+?[.?!](?:\*\*)?(?=\s+["“(*]*[A-Z0-9])/)?.[0];
  const whole = !first || first.split("**").length % 2 === 0;      // no second sentence, or a cut inside **bold**
  return whole ? [text] : [first, text.slice(first.length).trim()];
}

function prose(text) {
  const out = [];
  for (const block of text.split(/\n\s*\n/)) {
    let list = null, lines = [];
    const flush = () => {
      if (!lines.length) return;
      const caution = lines[0].startsWith("Note: ");
      const joined = lines.join(" ").replace(/^Note: (.)/, (_, c) => c.toUpperCase());
      if (caution) out.push(el("p", { class: "caution" }, inline(joined)));
      else if (out.length) out.push(el("p", {}, inline(joined)));
      else out.push(...splitLead(joined).map((t, i) => el("p", { class: i ? null : "lead" }, inline(t))));
      lines = [];
    };
    for (const line of block.split("\n").map((l) => l.trim()).filter(Boolean)) {
      const item = line.match(/^[-*•]\s+(.*)/);
      if (item) {
        flush();
        if (!list) out.push(list = el("ul"));
        list.append(el("li", {}, inline(item[1])));
      } else {
        list = null;
        lines.push(line);
      }
    }
    flush();
  }
  return out;
}

// ---- results -----------------------------------------------------------------------------------

async function copy(button, text) {
  const label = button.textContent;
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = "Copied";
  } catch {
    button.textContent = "Couldn't copy";
  }
  setTimeout(() => { button.textContent = label; }, 1500);
}

/** A bar beside each number, only when one measure is shown and it can't be negative. */
function barScale(part) {
  const measures = part.headers.flatMap((h, i) => (h.measure ? [i] : []));
  if (measures.length !== 1 || part.rows.length < 2) return null;
  const values = part.rows.map((r) => r[measures[0]] ?? 0), max = Math.max(...values);
  return max > 0 && Math.min(...values) >= 0 ? { column: measures[0], max } : null;
}

function table(part) {
  const bars = barScale(part);
  const cell = (text, r, c) => {
    const kind = part.headers[c].kind, number = kind === "number" || kind === "percent";
    if (bars?.column !== c) return el("td", { class: number ? "num" : kind === "date" ? "date" : null }, text);
    const bar = el("i");
    bar.style.width = `${(100 * (part.rows[r][c] ?? 0)) / bars.max}%`;
    return el("td", { class: "barred" }, el("div", { class: "meter" }, el("div", { "aria-hidden": "true" }, bar), el("span", {}, text)));
  };
  const row = (cells, r) => el("tr", {}, cells.map((text, c) => cell(text, r, c)));
  const body = el("tbody", {}, part.cells.slice(0, FIRST_ROWS).map(row));
  const rest = part.cells.length - FIRST_ROWS;
  const more = rest > 0 && el("button", { type: "button", class: "quiet", onclick: () => {
    body.append(...part.cells.slice(FIRST_ROWS).map((cells, i) => row(cells, i + FIRST_ROWS)));
    more.remove();
  } }, part.truncated ? `Show the first ${part.cells.length} of ${part.total_rows.toLocaleString("en-US")} rows` : `Show all ${part.cells.length} rows`);
  const copyButton = el("button", { type: "button", class: "quiet", onclick: () =>
    copy(copyButton, [part.headers.map((h) => h.label), ...part.cells].map((r) => r.join("\t")).join("\n")) }, "Copy table");
  return [
    el("div", { class: "scroll" }, el("table", {},
      el("thead", {}, el("tr", {}, part.headers.map((h, c) =>
        el("th", { scope: "col", class: h.kind === "number" || h.kind === "percent" ? "num" : null }, h.label)))),
      body)),
    el("div", { class: "tools" }, more, copyButton),
  ];
}

// One value that the sentence already gives needs no table.
const worthATable = (part) => part.rows.length > 1 || (part.rows.length === 1 && part.headers.filter((h) => h.measure).length > 1);

function results(reply) {
  const shown = reply.parts.filter(worthATable);
  if (!shown.length) return null;
  return el("div", { class: "data" }, shown.map((part) => el("figure", {},
    shown.length > 1 && el("h3", {}, part.question),
    part.role === "supporting" && el("p", { class: "why" }, `Added by analyst mode: ${part.purpose ?? "supporting view"}`),
    table(part))));
}

function workings(reply) {
  if (!reply.parts.length) return null;
  const written = reply.parts.filter((p) => p.source === "fallback").length;
  const source = !written ? "From approved metrics"
    : written === reply.parts.length ? "From SQL written by the model" : "From approved metrics and SQL written by the model";
  return el("details", { class: "how" },
    el("summary", {}, source, el("b", {}, "How this was worked out")),
    reply.parts.map((part) => {
      const copyButton = el("button", { type: "button", class: "quiet", onclick: () => copy(copyButton, part.sql) }, "Copy SQL");
      return el("section", {},
        reply.parts.length > 1 && el("h3", {}, part.question),
        part.explain.length > 0 && el("dl", {}, part.explain.map((f) => [el("dt", {}, f.label), el("dd", {}, f.value)])),
        part.assumptions.length > 0 && [el("h4", {}, "Assumptions the model made"), el("ul", {}, part.assumptions.map((a) => el("li", {}, a)))],
        el("div", { class: "sql-head" }, "SQL that ran", copyButton),
        el("pre", { tabindex: "0" }, part.sql));
    }));
}

// ---- one question and its answer ---------------------------------------------------------------

const KIND = { refuse: "This data can't answer that", unsupported: "This data can't answer that", failed: "No answer this time" };

function turnView(turn) {
  const { reply } = turn;
  const view = el("article", { class: "turn" }, el("h2", {}, turn.question));
  if (turn.pending) {
    const wait = el("span");
    const tick = () => {
      const s = Math.round((Date.now() - turn.started) / 1000);
      wait.textContent = turn.loading ? `Loading the ${title(state.current)} files first. This happens once and takes about 15 seconds. ${s} s`
        : `Working on it. ${s} s`;
    };
    tick();
    turn.timer = setInterval(tick, 1000);
    view.append(el("div", { class: "wait" }, el("span", { class: "pill" }), wait));
    return view;
  }
  if (turn.error) {
    view.append(el("div", { class: "problem" }, el("p", {}, turn.error),
      el("button", { type: "button", class: "action", onclick: () => !busy() && run(turn) }, "Try again")));
  }
  if (!reply) return view;

  if (reply.understood_as) view.append(el("p", { class: "understood" }, "Understood as: ", el("b", {}, reply.understood_as)));
  const text = el("div", { class: "text" }, KIND[reply.status] && el("p", { class: "kind" }, KIND[reply.status]), prose(reply.answer));
  if (reply.status === "failed" && !turn.error) {
    text.append(el("button", { type: "button", class: "action", onclick: () => !busy() && run(turn) }, "Try again"));
  }
  if (reply.suggestion) {
    text.append(el("div", { class: "offer" }, reply.suggestion,
      el("button", { type: "button", class: "action", onclick: () => !busy() && run(turn, true) }, "Run with analyst mode")));
  }
  const data = results(reply);
  const narrow = data && reply.parts.filter(worthATable).every((p) => p.headers.length <= 3);
  view.append(el("div", { class: narrow ? "body split" : "body" }, text, data));
  const how = workings(reply);
  if (how) view.append(how);
  return view;
}

// ---- drawing the page --------------------------------------------------------------------------

function refresh(turn) {
  clearInterval(turn.timer);
  const view = turnView(turn);
  if (turn.view?.isConnected) turn.view.replaceWith(view);
  else log.append(view);
  turn.view = view;
  drawRail();
}

function drawRail() {
  const turns = chat();
  $("datasets").replaceChildren(...state.datasets.map((d) => el("li", {}, el("button", {
    type: "button", "aria-current": d.name === state.current ? "true" : null, onclick: () => open(d.name) }, title(d.name)))));
  $("asked").replaceChildren(...turns.map((t) => el("li", {}, el("button", {
    type: "button", onclick: () => t.view.scrollIntoView({ block: "start" }) }, el("span", {}, t.question)))));
  $("asked-nav").hidden = $("new-chat").hidden = !turns.length;
  const waiting = Boolean(busy());
  send.textContent = waiting ? "Stop" : "Ask";
  input.placeholder = turns.length ? "Ask a follow-up" : `Ask about the ${state.current} data`;
}

function start() {
  const dataset = state.datasets.find((d) => d.name === state.current), examples = EXAMPLES[state.current] ?? dataset.examples;
  return el("div", { class: "start" },
    el("h1", {}, `Ask the ${state.current.replaceAll("_", " ")} data a question`),
    el("p", {}, dataset.description),
    examples.length > 0 && el("h2", {}, "Try one of these"),
    examples.length > 0 && el("ul", {}, examples.map((q) => el("li", {}, el("button", { type: "button", onclick: () => ask(q) }, q)))));
}

function open(name) {
  state.current = name;
  for (const turn of chat()) { clearInterval(turn.timer); turn.view = turnView(turn); }
  log.replaceChildren(...(chat().length ? chat().map((t) => t.view) : [start()]));
  log.scrollTop = chat().length ? log.scrollHeight : 0;
  drawRail();
  save();
}

function ask(question) {
  question = question.trim();
  if (!question || busy() || !state.current) return;
  if (!chat().length) log.replaceChildren();
  const turn = { question, analyst: analyst.checked };
  chat().push(turn);
  run(turn);
  turn.view.scrollIntoView({ block: "start" });
}

function fit() {
  input.style.height = "auto";
  input.style.height = `${input.scrollHeight}px`;
}

$("composer").addEventListener("submit", (e) => {
  e.preventDefault();
  if (busy()) return busy().stop.abort();
  if (!input.value.trim()) return input.focus();
  ask(input.value);
  input.value = "";
  fit();
  input.focus();
});
input.addEventListener("input", fit);
input.addEventListener("keydown", (e) => {
  if (e.key !== "Enter" || e.shiftKey || e.isComposing) return;
  e.preventDefault();
  if (!busy()) $("composer").requestSubmit();   // Enter never stops a running question by accident
});
$("new-chat").addEventListener("click", () => {
  busy()?.stop.abort();
  state.chats[state.current] = [];
  open(state.current);
  input.focus();
});

async function load() {
  try {
    state.datasets = await call("/datasets");
  } catch (e) {
    log.replaceChildren(el("div", { class: "start problem" }, el("p", {}, e.message),
      el("button", { type: "button", class: "action", onclick: load }, "Try again")));
    return;
  }
  if (!state.datasets.length) {
    log.replaceChildren(el("div", { class: "start" }, el("p", {}, "No datasets yet. Run scripts/generate_synthetic_data.py, then restart the server.")));
    return;
  }
  const saved = restore(), known = (name) => state.datasets.some((d) => d.name === name);
  state.chats = Object.fromEntries(Object.entries(saved.chats ?? {}).filter(([name]) => known(name)));
  const asked = new URLSearchParams(location.search).get("data");      // chat.html?data=diabetes
  history.replaceState(null, "", location.pathname);                  // a refresh then keeps the last one open
  open([asked, saved.current].find(known) ?? state.datasets[0].name);
}

load();
