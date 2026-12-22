// Calls to the FastAPI server (src/pharmasql/api.py). Every error message can be shown to the person.

export interface Dataset { name: string; description: string; uploaded: boolean }
export interface Table { name: string; source: string; rows: number; notes: string[]; columns: { name: string; role: string; examples: string[] }[] }
/** total: its value over all the data; null = it doesn't run. */
export interface Metric { name: string; label: string; description: string; formula: string; total: string | null }
export interface Question { topic: string; question: string; assumed: string }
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
  } catch {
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

const post = <T,>(path: string, body: unknown) =>
  call<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
const uploadPath = (name: string) => `/uploads/${encodeURIComponent(name)}`;

export const getUpload = (name: string) => call<Upload>(uploadPath(name));

/** Starts the draft in the background; the definitions page follows its progress. */
export const startDraft = (name: string, body: { notes?: string; answers?: Question[] }) => post<Upload>(`${uploadPath(name)}/draft`, body);

/** Checks the definitions against the data and saves them. Metrics not listed stay as drafted. */
export const approve = (name: string, body: { metrics: MetricEdit[] } | { layer_yaml: string }) => post<unknown>(`${uploadPath(name)}/approve`, body);

export const title = (name: string) => name.charAt(0).toUpperCase() + name.slice(1).replaceAll("_", " ");

export const definitionsUrl = (name: string) => `/setup.html?name=${encodeURIComponent(name)}`;
// Not rebuilt in React yet (frontend/).
export const chatUrl = (name: string) => `/chat.html?data=${encodeURIComponent(name)}`;
