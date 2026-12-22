// Landing page: the worked example under "How it works", and the upload form.

import { capsule } from "./capsule.js";
import { call, el } from "./shared.js";

const $ = (id) => document.getElementById(id);

$("picture").append(capsule("running"));

// ---- how it works: one real question on the diabetes sample data, as each step produced it -----

const SQL = `WITH "rx_weekly_agg" AS (
  SELECT
    "territory_alignment"."region" AS "region",
    SUM("rx_weekly"."trx") FILTER(WHERE
      "product_master"."is_promoted_brand" = 'Y') AS "brand_trx",
    SUM("rx_weekly"."trx") AS "trx"
  FROM "rx_weekly"
  JOIN "hcp_master"
    ON "rx_weekly"."hcp_id" = "hcp_master"."hcp_id"
  JOIN "territory_alignment"
    ON "hcp_master"."territory_id" = "territory_alignment"."territory_id"
  JOIN "product_master"
    ON "rx_weekly"."product_id" = "product_master"."product_id"
  WHERE
    CAST("rx_weekly"."week_ending_date" AS DATE)
      BETWEEN CAST('2026-04-01' AS DATE) AND CAST('2026-06-30' AS DATE)
  GROUP BY
    1
)
SELECT
  "region",
  "brand_trx" * 1.0 / NULLIF("trx", 0) AS "market_share"
FROM "rx_weekly_agg"
ORDER BY
  "region"`;

const facts = (...pairs) => el("dl", {}, pairs.map(([k, v]) => [el("dt", {}, k), el("dd", {}, v)]));
const STEPS = [
  { who: "AI", title: "The question is read", text: "AI picks from your approved list", show: () => [
    el("h3", {}, "What the AI returns"),
    facts(["Measure", "TRx market share"], ["Split by", "Region"], ["From", "1 April 2026"], ["To", "30 June 2026"]),
    el("p", { class: "small" }, "It only fills in this short form. It doesn’t write SQL or see a number yet. Names are checked against the real values in your data, so a misspelled brand gets “did you mean”.")] },
  { who: "You", title: "Your definition is looked up", text: "The semantic layer, approved by your team", show: () => [
    el("h3", {}, "TRx market share"),
    facts(["Means", "Glucavex TRx as a share of total market TRx"], ["Calculated as", "Glucavex TRx divided by TRx"], ["Includes", "All products in the market"]),
    el("p", { class: "small" }, "TRx is total prescriptions, new plus refills. For your own data, AI drafts these definitions and you correct them before anyone can ask a question.")] },
  { who: "Code", title: "The SQL is built", text: "Same definition in, same SQL out", show: () => [
    el("h3", {}, "SQL from the compiler"), el("pre", { tabindex: "0" }, SQL)] },
  { who: "Code", title: "The database answers", text: "DuckDB, locked to reading", show: () => [
    el("h3", {}, "TRx market share, Q2 2026"),
    el("table", {}, el("tbody", {}, [["Northeast", "25.2%"], ["Midwest", "21.9%"], ["Southeast", "18.0%"], ["South Central", "14.8%"], ["West", "12.5%"]]
      .map((row) => el("tr", {}, row.map((c) => el("td", {}, c))))))] },
  { who: "AI", title: "The answer is written", text: "AI turns the table into a sentence", show: () => [
    el("p", { class: "big" }, "Glucavex’s Q2 2026 TRx market share ranges from 12.5% in the West to 25.2% in the Northeast."),
    el("p", { class: "small" }, "The numbers are already formatted when the AI gets them, so it can copy them. The table, definition and SQL are shown beside the answer.")] },
];

function showStep(index) {
  $("steps").replaceChildren(...STEPS.map((s, i) => el("li", {}, el("button", {
    type: "button", "aria-current": i === index ? "step" : null, onclick: () => { showStep(i); $("steps").children[i].firstChild.focus(); },
  }, el("span", { class: `who ${s.who.toLowerCase()}` }, s.who), el("b", {}, s.title), el("span", {}, s.text)))));
  $("artefact").replaceChildren(...STEPS[index].show());
}
showStep(0);

for (const row of document.querySelectorAll(".pills")) {
  row.append(...Array.from({ length: 31 }, (_, i) => el("i", { class: i < Number(row.dataset.right) ? "right" : null })));
}

// ---- upload ------------------------------------------------------------------------------------

const TYPES = /\.(xlsx|xlsm|csv)$/i;
let files = [];

function problem(text) {
  $("problem-text").textContent = text;
  $("problem-text").hidden = !text;
}

function add(list) {
  const picked = [...list], usable = picked.filter((f) => TYPES.test(f.name));
  const wrong = picked.filter((f) => !TYPES.test(f.name)).map((f) => f.name);
  problem(wrong.length ? `Can't read ${wrong.join(", ")}. Use .xlsx, .xlsm or .csv files.` : "");
  files = [...files.filter((f) => !usable.some((u) => u.name === f.name)), ...usable];
  if (files.length && !$("name").value) $("name").value = files[0].name.replace(TYPES, "").replace(/[_-]+/g, " ");
  draw();
}

function draw() {
  $("chosen").replaceChildren(...files.map((f) => el("li", {}, f.name, el("button", {
    type: "button", "aria-label": `Remove ${f.name}`, onclick: () => { files = files.filter((x) => x !== f); draw(); } }, "Remove"))));
  $("more").hidden = !files.length;
}

$("files").addEventListener("change", (e) => { add(e.target.files); e.target.value = ""; });
for (const type of ["dragenter", "dragover"]) {
  $("drop").addEventListener(type, (e) => { e.preventDefault(); $("drop").classList.add("over"); });
}
for (const type of ["dragleave", "drop"]) {
  $("drop").addEventListener(type, (e) => { e.preventDefault(); $("drop").classList.remove("over"); });
}
$("drop").addEventListener("drop", (e) => add(e.dataTransfer.files));

$("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!files.length) return;
  const body = new FormData();
  body.append("name", $("name").value.trim());
  for (const f of files) body.append("files", f);
  problem("");
  $("form").hidden = true;
  $("working").hidden = false;
  $("loader").replaceChildren(capsule("running"));
  try {
    const made = await call("/uploads", { method: "POST", body });
    location.href = `setup.html?name=${encodeURIComponent(made.name)}`;
  } catch (error) {
    $("form").hidden = false;
    $("working").hidden = true;
    problem(error.message);
  }
});
// Coming back with the browser's Back button can restore the page mid-upload.
addEventListener("pageshow", () => { $("form").hidden = false; $("working").hidden = true; });
