// Used by every page: building elements safely, and calling the server.

/** el("p", {class: "x", onclick: f}, "text", node): strings always become text nodes, never HTML. */
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === false || value === null) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

/** fetch + JSON. Throws an Error whose message can be shown to the person. */
export async function call(path, options) {
  let res;
  try {
    res = await fetch(path, options);
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new Error("Can't reach the server. Check that scripts/serve.py is still running, then try again.");
  }
  const body = await res.json().catch(() => null);
  if (!res.ok || body === null) {
    throw new Error(typeof body?.detail === "string" ? body.detail : `The server replied with an error (${res.status}).`);
  }
  return body;
}

export const post = (path, body, options = {}) => call(path, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), ...options });

export const title = (name) => name.charAt(0).toUpperCase() + name.slice(1).replaceAll("_", " ");
