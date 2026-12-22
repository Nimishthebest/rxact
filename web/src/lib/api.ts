// Calls to the FastAPI server (src/pharmasql/api.py). Every error message can be shown to the person.

/** loaded: its files are in memory, so the first question is quick. */
export interface Dataset { name: string; description: string; loaded: boolean; uploaded: boolean; examples: string[] }
export interface Table { name: string; source: string; rows: number; notes: string[]; columns: { name: string; role: string; examples: string[] }[] }
/** total: its value over all the data; null = it doesn't run. */
export interface Metric { name: string; label: string; description: string; formula: string; total: string | null; tables: string[] }
export interface Question { topic: string; question: string; assumed: string; other_answers: string[] }
export interface Review {
  metrics: Metric[]; questions: Question[]; layer_yaml: string;
  dimensions: { label: string; description: string; values: string[] }[];
  left_out: string[]; problems: string[]; warnings: string[];
}
export interface Upload {
  name: string; status: "uploaded" | "drafting" | "review" | "failed" | "approved"; step: string; error: string | null;
  tables: Table[]; joins: string[]; review: Review | null;
}
export interface MetricEdit { name: string; label: string; description: string; keep: boolean }

async function call<T>(path: string, options?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, options);
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new Error("Can’t reach the server. Check that scripts/serve.py is still running, then try again.");
  }
  const body = await res.json().catch(() => null);
  if (!res.ok || body === null) {
    throw new Error(typeof body?.detail === "string" ? body.detail : `The server replied with an error (${res.status}).`);
  }
  return body as T;
}

export const getDatasets = () => call<Dataset[]>("/datasets");

export function uploadFiles(name: string, files: File[]) {
  const body = new FormData();
  body.append("name", name);
  for (const file of files) body.append("files", file);
  return call<Upload>("/uploads", { method: "POST", body });
}

const post = <T,>(path: string, body: unknown, signal?: AbortSignal) =>
  call<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal });
const uploadPath = (name: string) => `/uploads/${encodeURIComponent(name)}`;

export const getUpload = (name: string) => call<Upload>(uploadPath(name));

/** Starts the draft in the background; the definitions page follows its progress. */
export const startDraft = (name: string, body: { notes?: string; answers?: Question[] }) => post<Upload>(`${uploadPath(name)}/draft`, body);

/** How the text being typed could go on; "" = nothing to suggest. about: the metric's name, or the question. */
export type SuggestBox = "notes" | "meaning" | "answer";
export const suggest = (name: string, body: { box: SuggestBox; about: string; text: string }, signal: AbortSignal) =>
  post<{ text: string }>(`${uploadPath(name)}/suggest`, body, signal);

/** Checks the definitions against the data and saves them. Metrics not listed stay as drafted. */
export const approve = (name: string, body: { metrics: MetricEdit[] } | { layer_yaml: string }) => post<unknown>(`${uploadPath(name)}/approve`, body);

/** The definitions a dataset answers with right now. editable: false for the sample datasets. */
export interface Definitions { editable: boolean; metrics: Metric[]; dimensions: Review["dimensions"]; layer_yaml: string }
const definitionsPath = (name: string) => `/datasets/${encodeURIComponent(name)}/definitions`;
export const getDefinitions = (name: string) => call<Definitions>(definitionsPath(name));
/** Checked against the data first; if that fails, the ones in use stay. */
export const changeDefinitions = (name: string, body: { metrics: MetricEdit[] } | { layer_yaml: string }) => post<Definitions>(definitionsPath(name), body);

export const title = (name: string) => name.charAt(0).toUpperCase() + name.slice(1).replaceAll("_", " ");

export const definitionsUrl = (name: string) => `/setup.html?name=${encodeURIComponent(name)}`;
export const chatUrl = (name: string) => `/chat.html?data=${encodeURIComponent(name)}`;

// ---- the chat ----------------------------------------------------------------------------------

export interface Part {
  question: string; role: string; purpose: string | null;
  source: string;                                  // "semantic" (approved metrics) or "fallback" (SQL the AI wrote)
  assumptions: string[]; sql: string; explain: { label: string; value: string }[];
  headers: { label: string; kind: string; measure: boolean }[];
  rows: (string | number | boolean | null)[][];    // raw values, for bar lengths and charts only
  cells: string[][];                               // the same rows as text, formatted exactly as in the answer
  total_rows: number; truncated: boolean;
}
export interface Reply {
  question: string; understood_as: string | null; status: string; answer: string; suggestion: string | null; parts: Part[];
}
export interface HistoryTurn { question: string; understood_as: string | null; answer: string }

/** The server stores no chats: each question carries the turns before it. */
export const ask = (body: { dataset: string; question: string; analyst: boolean; history: HistoryTurn[] }, signal: AbortSignal) =>
  post<Reply>("/ask", body, signal);
