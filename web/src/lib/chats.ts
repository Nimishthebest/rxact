import { useEffect, useRef, useState } from "react";
import { ask, type Dataset, type Reply } from "@/lib/api";

export interface Turn {
  id: string; question: string; analyst: boolean;
  reply?: Reply; error?: string; started?: number;      // started: waiting for the answer since then
  loading?: boolean;                                    // the dataset's files have to be read first
}
type Chats = Record<string, Turn[]>;

const MAX_TURNS = 5;                    // earlier turns sent with a question (the server uses the last 5)
const STORE = "pharmasql-chats";        // sessionStorage: survives a refresh, gone when the tab closes

export function savedChats(): { current?: string; chats: Chats } {
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORE) ?? "{}");
    const chats = Object.entries(saved.chats ?? {}).map(([name, turns]) => [name, (turns as Turn[]).map((t) => ({ ...t, id: t.id ?? crypto.randomUUID() }))]);
    return { current: saved.current, chats: Object.fromEntries(chats) };
  } catch {
    return { chats: {} };
  }
}

/** One chat per dataset. A question keeps running when the person looks at another dataset. */
export function useChats(current: string | undefined, onLoaded: (dataset: string) => void) {
  const [chats, setChats] = useState<Chats>(() => savedChats().chats);
  const running = useRef(new Map<string, AbortController>());      // by turn id

  useEffect(() => {
    if (!current) return;
    const done = Object.entries(chats).map(([name, turns]) => [name, turns.filter((t) => t.reply).map(({ id, question, analyst, reply }) => ({ id, question, analyst, reply }))]);
    try { sessionStorage.setItem(STORE, JSON.stringify({ current, chats: Object.fromEntries(done) })); } catch { /* full or blocked: the chat just won't survive a refresh */ }
  }, [chats, current]);

  const turns = (current && chats[current]) || [];
  const busy = turns.find((t) => t.started);

  /** Ask a new question, or ask `turn` again, with the turns before it as context. */
  async function run(dataset: Dataset, question: string, analyst: boolean, turn?: Turn) {
    if (busy) return;
    const { name } = dataset, id = turn?.id ?? crypto.randomUUID(), stop = new AbortController();
    const update = (change: Partial<Turn>) => setChats((all) => ({ ...all, [name]: (all[name] ?? []).map((t) => (t.id === id ? { ...t, ...change } : t)) }));
    const waiting = { started: Date.now(), loading: !dataset.loaded, error: undefined };
    if (turn) update(waiting);
    else setChats((all) => ({ ...all, [name]: [...(all[name] ?? []), { id, question, analyst, ...waiting }] }));

    const before = turn ? turns.slice(0, turns.findIndex((t) => t.id === id)) : turns;
    const history = before.flatMap(({ reply: r }) => (r ? [{ question: r.question, understood_as: r.understood_as, answer: r.answer }] : [])).slice(-MAX_TURNS);
    running.current.set(id, stop);
    try {
      const reply = await ask({ dataset: name, question, analyst, history }, stop.signal);
      update({ reply, analyst, started: undefined });
      onLoaded(name);
    } catch (e) {
      update({ error: (e as Error).name === "AbortError" ? "Stopped." : (e as Error).message, started: undefined });
    }
    running.current.delete(id);
  }

  const stop = () => { if (busy) running.current.get(busy.id)?.abort(); };
  const clear = () => { stop(); if (current) setChats((all) => ({ ...all, [current]: [] })); };
  return { turns, busy, run, stop, clear };
}
