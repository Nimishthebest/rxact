// Setup page for an uploaded dataset. The server holds the state (GET /uploads/{name}), so a refresh
// or a closed tab picks up where things stand: uploaded -> drafting -> review -> approved -> chat.

import { capsule } from "./capsule.js";
import { call, el, post, title } from "./shared.js";

const $ = (id) => document.getElementById(id);
const name = new URLSearchParams(location.search).get("name") ?? "";
const url = `/uploads/${encodeURIComponent(name)}`;
const page = $("page");
const pause = (ms) => new Promise((done) => setTimeout(done, ms));
const show = (...nodes) => { page.replaceChildren(...nodes.filter(Boolean)); scrollTo(0, 0); };
const count = (n, one, many = `${one}s`) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

// ---- loading animation -------------------------------------------------------------------------

function loading(heading, note) {
  const picture = capsule("running"), step = el("h1", {}, heading), time = el("p", {}, note);
  show(el("div", { class: "loading" }, picture, step, time));
  return { picture, step, time };
}

async function follow() {
  const started = Date.now();
  const { step, time } = loading("Reading your columns", "This usually takes one to two minutes.");
  for (;;) {
    const state = await call(url);
    if (state.status !== "drafting") return route(state);
    if (step.textContent !== state.step) { step.textContent = state.step; $("status").textContent = state.step; }
    time.textContent = `This usually takes one to two minutes. ${Math.round((Date.now() - started) / 1000)} s so far.`;
    await pause(1200);
  }
}

async function openChat() {
  const { picture } = loading("Opening your chat", "Your definitions are saved.");
  $("status").textContent = "Opening your chat";
  await pause(700);
  picture.classList.replace("running", "closed");
  await pause(900);
  location.replace(`chat.html?data=${encodeURIComponent(name)}`);
}

// ---- pieces ------------------------------------------------------------------------------------

/** A button that shows its problem in `alert` and can't be pressed twice while it works. */
function button(text, className, alert, work) {
  const b = el("button", { type: "button", class: className, onclick: async () => {
    alert.hidden = b.disabled = true;
    try {
      await work();
    } catch (e) {
      alert.textContent = e.message;
      alert.hidden = false;
      alert.scrollIntoView({ block: "nearest" });
    }
    b.disabled = false;
  } }, text);
  return b;
}

const warning = () => el("p", { class: "caution", role: "alert", hidden: true });

function definitionFile(text, alert) {
  const box = el("textarea", { class: "yaml", spellcheck: "false", "aria-label": "Definitions as YAML" });
  box.value = text;
  const pick = el("input", { type: "file", accept: ".yaml,.yml", "aria-label": "Open a YAML file", onchange: async () => {
    if (pick.files[0]) box.value = await pick.files[0].text();
  } });
  return [pick, box, el("div", { class: "actions" }, button("Check it and open the chat", "action", alert, async () => {
    if (!box.value.trim()) throw new Error("Paste your definitions or open a file first.");
    await post(`${url}/approve`, { layer_yaml: box.value });
    await openChat();
  }))];
}

// ---- 1. the files are in -----------------------------------------------------------------------

function uploaded(state) {
  const alert = warning(), own = warning();
  const notes = el("textarea", { id: "notes", rows: 4, maxlength: 4000,
    placeholder: "Our brand is … Only submitted calls count. Our market is …" });
  if (state.error) { alert.textContent = state.error; alert.hidden = false; }
  show(
    el("h1", {}, "Now say what your numbers mean"),
    el("p", {}, `Your files are in: ${count(state.tables.length, "table")}, ${count(state.tables.reduce((n, t) => n + t.rows, 0), "row")}. `
      + "Next come the definitions, also called the semantic layer. AI writes a first draft of each metric and you correct it."),
    el("section", {},
      el("h2", {}, el("label", { for: "notes" }, "Anything the files don’t say?")),
      el("p", {}, "Which brand is yours is the most useful thing to add. You can leave this empty."),
      el("div", { class: "actions" }, notes),
      alert,
      el("div", { class: "actions" }, button("Draft the definitions", "action solid big", alert, async () => {
        await post(`${url}/draft`, { notes: notes.value });
        follow().catch(failed);
      })),
      el("p", {}, "This sends column names, value ranges and common values to Claude. Whole rows are never sent at this step.")),
    el("section", {},
      el("h2", {}, "What we found in your files"),
      el("div", { class: "tables" }, state.tables.map((t) => el("details", {},
        el("summary", {}, t.name, el("span", {}, `${count(t.rows, "row")}, from ${t.source}`)),
        t.notes.map((n) => el("p", { class: "caution" }, n)),
        el("ul", { class: "cols" }, t.columns.map((c) => el("li", {}, c.name, el("span", {}, c.examples.join(", ") || ROLES[c.role])))))),
      state.joins.length > 0 && el("details", {}, el("summary", {}, "How the tables connect", el("span", {}, count(state.joins.length, "link"))),
        el("ul", {}, state.joins.map((j) => el("li", {}, j)))))),
    el("section", {},
      el("details", {}, el("summary", {}, "I already have a semantic layer file"), el("div", {}, own, definitionFile("", own)))));
}
const ROLES = { id: "ID", time: "Date", measure: "Number", dimension: "Text" };

// ---- 2. the person checks the definitions ------------------------------------------------------

function review(state) {
  const r = state.review, alert = warning(), redo = warning(), file = warning();
  if (state.error) { redo.textContent = state.error; redo.hidden = false; }

  const answers = r.questions.map((q, i) => {
    const box = el("textarea", { id: `q${i}`, rows: 3 });
    box.value = q.assumed;
    return { ...q, box, changed: () => box.value.trim() !== q.assumed.trim() };
  });
  const changed = () => answers.filter((a) => a.changed());

  const metrics = r.metrics.map((m, i) => {
    const label = el("input", { type: "text", class: "label", maxlength: 80, "aria-label": "Metric name" });
    const meaning = el("textarea", { rows: 2, maxlength: 600, "aria-label": `What ${m.label} means`, placeholder: "What does this mean to your team?" });
    label.value = m.label;
    meaning.value = m.description;
    const row = el("li"), edit = { name: m.name, keep: true, label, meaning };
    const draw = () => row.replaceChildren(...(edit.keep ? [
      el("div", {}, label, meaning, el("p", { class: "formula" }, `Calculated as: ${m.formula}`)),
      el("div", { class: "side" },
        el("p", { class: "total" }, m.total ?? "Doesn’t run", el("small", {}, m.total === null ? "needs fixing or removing" : "over all your data")),
        el("button", { type: "button", class: "quiet", "aria-label": `Remove ${m.label}`, onclick: () => { edit.keep = false; draw(); } }, "Remove")),
    ] : [el("div", { class: "gone" }, el("s", {}, label.value),
      el("button", { type: "button", class: "quiet", "aria-label": `Put back ${m.label}`, onclick: () => { edit.keep = true; draw(); } }, "Put back"))]));
    draw();
    return { row, edit };
  });

  show(
    el("h1", {}, "Check what your numbers mean"),
    el("p", {}, "AI wrote this draft from your columns. You know the business, so fix anything that’s wrong. Nobody can ask questions until you approve it."),
    r.problems.length > 0 && el("p", { class: "caution" }, `Some definitions don’t run on your data yet. Fix or remove them:\n${r.problems.map((p) => `- ${p}`).join("\n")}`),
    answers.length > 0 && el("section", {},
      el("h2", {}, `${count(answers.length, "question")} only you can answer`),
      el("p", {}, "Each box shows what the draft assumes. Leave it if that’s right. If you change any, update the definitions before editing the list below, because updating rewrites it."),
      el("ul", { class: "questions" }, answers.map((a, i) => el("li", {}, el("label", { for: `q${i}` }, a.question), a.box))),
      redo,
      el("div", { class: "actions" }, button("Update the definitions with my answers", "action", redo, async () => {
        if (!changed().length) throw new Error("You haven’t changed any answers, so there’s nothing to update.");
        await post(`${url}/draft`, { answers: answers.map((a) => ({ topic: a.topic, question: a.question, assumed: a.box.value.trim() })) });
        follow().catch(failed);
      }))),
    el("section", {},
      el("h2", {}, `Your ${count(metrics.length, "metric")}`),
      el("p", {}, "The big number is each metric’s value over all your data. If it looks wrong, the definition probably is."),
      el("ul", { class: "metrics" }, metrics.map((m) => m.row))),
    el("section", {},
      el("details", {}, el("summary", {}, `What people can split and filter by (${r.dimensions.length})`),
        el("ul", { class: "cols" }, r.dimensions.map((d) => el("li", {}, el("b", {}, d.label), el("span", {}, d.values.join(", ") || d.description))))),
      r.left_out.length > 0 && el("details", {}, el("summary", {}, `Left out of the draft (${r.left_out.length})`), el("ul", {}, r.left_out.map((x) => el("li", {}, x)))),
      r.warnings.length > 0 && el("details", {}, el("summary", {}, `Worth knowing (${r.warnings.length})`), el("ul", {}, r.warnings.map((x) => el("li", {}, x)))),
      el("details", {}, el("summary", {}, "Edit the full definition file"),
        el("div", {}, el("p", {}, "For changes the list above doesn’t cover, such as a formula. This replaces any edits you made above."), file, definitionFile(r.layer_yaml, file)))),
    el("div", { class: "approve" }, alert, el("div", { class: "row" },
      el("p", {}, "Happy with it? Every answer will use these definitions."),
      button("Approve and open the chat", "action solid big", alert, async () => {
        if (changed().length) throw new Error("You changed an answer that isn’t in the definitions yet. Update the definitions with your answers first, or change it back.");
        const empty = metrics.find((m) => m.edit.keep && !m.edit.label.value.trim());
        if (empty) { empty.edit.label.focus(); throw new Error("Every metric needs a name."); }
        await post(`${url}/approve`, { metrics: metrics.map(({ edit }) => ({
          name: edit.name, keep: edit.keep, label: edit.label.value.trim() || edit.name, description: edit.meaning.value })) });
        await openChat();
      }))));
}

// ---- which step --------------------------------------------------------------------------------

function failed(error) {
  show(el("h1", {}, "That didn’t work"), el("p", {}, error.message), el("div", { class: "actions" },
    el("button", { type: "button", class: "action solid", onclick: start }, "Try again"),
    el("a", { class: "action", href: "/#upload" }, "Upload other files")));
}

function route(state) {
  if (state.status === "approved") return openChat();
  if (state.status === "drafting") return follow();
  return state.status === "review" ? review(state) : uploaded(state);
}

async function start() {
  $("dataset").textContent = title(name);
  loading("Opening your data", "");
  try {
    await route(await call(url));
  } catch (e) {
    failed(e);
  }
}

start();
