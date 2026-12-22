// Calls to the FastAPI server (src/pharmasql/api.py). Every error message can be shown to the person.

export interface Dataset { name: string; description: string; uploaded: boolean }
export interface Upload { name: string; status: string }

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

/** Starts the draft in the background; the definitions page follows its progress. */
export const startDraft = (name: string, notes: string) =>
  call<Upload>(`/uploads/${encodeURIComponent(name)}/draft`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ notes }),
  });

// Pages not rebuilt in React yet (frontend/).
export const definitionsUrl = (name: string) => `/setup.html?name=${encodeURIComponent(name)}`;
export const chatUrl = (name: string) => `/chat.html?data=${encodeURIComponent(name)}`;
