import { useEffect, useRef, useState } from "react";
import { ArrowUp, Plus, SlidersHorizontal, Square } from "lucide-react";
import { Answer } from "@/components/chat/answer";
import { DefinitionsPanel } from "@/components/chat/definitions-panel";
import { Start } from "@/components/chat/start";
import { Mark } from "@/components/mark";
import { Problem } from "@/components/problem";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { getDatasets, title, type Dataset } from "@/lib/api";
import { savedChats, useChats } from "@/lib/chats";
import { cn } from "@/lib/utils";

// Starting points for the sample datasets, from the golden question sets. Uploaded ones get theirs from the server.
const EXAMPLES: Record<string, string[]> = {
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
const ASKED_FOR = new URLSearchParams(location.search).get("data");      // chat.html?data=diabetes

export function Chat() {
  const [datasets, setDatasets] = useState<Dataset[] | null>(null);
  const [failure, setFailure] = useState("");
  const [current, setCurrent] = useState<string>();
  const [analyst, setAnalyst] = useState(false);
  const [editing, setEditing] = useState(false);
  const [opened, setOpened] = useState<string[]>([]);                    // their panels stay mounted, so closing one loses nothing
  const log = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const { turns, busy, run, stop, clear } = useChats(current, (name) => setDatasets((all) => all && all.map((d) => (d.name === name ? { ...d, loaded: true } : d))));
  const dataset = datasets?.find((d) => d.name === current);

  async function load() {
    setFailure("");
    try {
      const all = await getDatasets(), known = (name?: string | null) => all.some((d) => d.name === name);
      setDatasets(all);
      setCurrent([ASKED_FOR, savedChats().current].find(known) ?? all[0]?.name);
      history.replaceState(null, "", location.pathname);                 // a refresh then keeps the last one open
    } catch (e) {
      setFailure((e as Error).message);
    }
  }
  useEffect(() => { void load(); }, []);

  // The latest question sits at the top, so its answer appears in view. Its article is always a screen tall to allow that.
  const last = turns.at(-1)?.id;
  useEffect(() => {
    if (last) document.getElementById(last)?.scrollIntoView({ block: "start" });
    else log.current?.scrollTo(0, 0);
  }, [current, last]);

  const showDefinitions = () => { setEditing(!editing); if (current && !opened.includes(current)) setOpened([...opened, current]); };
  const choose = (name: string) => { setCurrent(name); setEditing(false); };
  const newChat = () => { clear(); input.current?.focus(); };
  const examples = dataset ? EXAMPLES[dataset.name] ?? dataset.examples : [];

  return (
    <div className="flex h-dvh max-md:flex-col">
      <header className="flex min-h-16 shrink-0 flex-wrap items-center gap-2 border-b px-4 py-2 md:hidden">
        <a href="/" aria-label="Pharma Semantic SQL, home"><Mark /></a>
        {datasets && <select aria-label="Data" value={current} onChange={(e) => choose(e.target.value)} className="type-ui h-10 min-w-0 flex-1 rounded-md border border-input bg-background px-2 font-semibold">
          {datasets.map((d) => <option key={d.name} value={d.name}>{title(d.name)}</option>)}
        </select>}
        {dataset && <Button variant="ghost" size="icon" aria-label="Definitions" aria-expanded={editing} onClick={showDefinitions}><SlidersHorizontal /></Button>}
        {turns.length > 0 && <Button variant="ghost" size="icon" aria-label="New chat" onClick={newChat}><Plus /></Button>}
        <div className="ml-auto"><ThemeToggle /></div>
      </header>

      <aside className="flex w-[280px] shrink-0 flex-col border-r bg-sidebar max-md:hidden">
        <a href="/" className="type-ui flex h-16 shrink-0 items-center gap-2 px-5 font-semibold"><Mark />Pharma Semantic SQL</a>
        <div className="min-h-0 flex-1 overflow-y-auto px-3 pb-4">
          {turns.length > 0 && <Button className="mt-1 mb-3 w-full" onClick={newChat}><Plus aria-hidden="true" />New chat</Button>}
          <nav aria-labelledby="data-label">
            <h2 id="data-label" className="type-small px-3 py-2 text-muted-foreground">Data</h2>
            <ul>{datasets?.map((d) => (
              <li key={d.name}><button type="button" aria-current={d.name === current || undefined} onClick={() => choose(d.name)}
                className={cn("type-ui min-h-10 w-full rounded-md px-3 py-2 text-left transition-colors wrap-anywhere hover:bg-accent", d.name === current && "bg-accent font-semibold text-accent-foreground")}>{title(d.name)}</button></li>
            ))}</ul>
            {dataset && <button type="button" aria-expanded={editing} onClick={showDefinitions} className={cn("type-ui mt-2 flex min-h-10 w-full items-center gap-2 rounded-md px-3 text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground", editing && "bg-accent text-accent-foreground")}><SlidersHorizontal className="size-4" aria-hidden="true" />Definitions</button>}
            <a href="/#upload" className="type-ui flex min-h-10 items-center gap-2 rounded-md px-3 text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground"><Plus className="size-4" aria-hidden="true" />Add your data</a>
          </nav>
          {turns.length > 0 && (
            <nav aria-labelledby="asked-label" className="mt-6">
              <h2 id="asked-label" className="type-small px-3 py-2 text-muted-foreground">In this chat</h2>
              <ol>{turns.map((t) => (
                <li key={t.id}><button type="button" onClick={() => document.getElementById(t.id)?.scrollIntoView({ block: "start" })}
                  className="type-ui min-h-10 w-full rounded-md px-3 py-2 text-left font-normal transition-colors hover:bg-accent hover:text-accent-foreground"><span className="line-clamp-2 wrap-anywhere">{t.question}</span></button></li>
              ))}</ol>
            </nav>
          )}
        </div>
        <div className="flex items-center justify-between border-t py-2 pr-3 pl-6"><span className="type-small text-muted-foreground">Made by Nimish Shukla</span><ThemeToggle /></div>
      </aside>

      <main className="flex min-h-0 min-w-0 flex-1 flex-col">
        <div ref={log} className="relative min-h-0 flex-1 overflow-y-auto px-4 [container-type:size] [scrollbar-gutter:stable_both-edges] [scrollbar-width:thin] sm:px-8">
          {dataset && !turns.length && <Start dataset={dataset} examples={examples} onAsk={(q) => void run(dataset, q, analyst)} />}
          <div className="mx-auto max-w-[800px]">
            {failure && <div className="grid justify-items-start gap-4 py-12"><Problem>{failure}</Problem><Button onClick={load}>Try again</Button></div>}
            {datasets?.length === 0 && <p className="type-body py-12">No datasets yet. Run scripts/generate_synthetic_data.py, then restart the server.</p>}
            {dataset && turns.map((t) => <Answer key={t.id} turn={t} dataset={title(dataset.name)} busy={!!busy} again={(withAnalyst) => void run(dataset, t.question, withAnalyst, t)} />)}
          </div>
        </div>
        {dataset && <Composer {...{ input, analyst, setAnalyst, stop }} wide={!turns.length && !editing} key={dataset.name} busy={!!busy} onAsk={(q) => void run(dataset, q, analyst)}
          placeholder={turns.length ? "Ask a follow-up" : `Ask about the ${dataset.name.replaceAll("_", " ")} data`} />}
      </main>

      {opened.map((name) => <DefinitionsPanel key={name} name={name} open={editing && name === current} onClose={() => setEditing(false)}
        onSaved={() => { getDatasets().then(setDatasets, () => {}); }} />)}
    </div>
  );
}

function Composer({ input, busy, wide, analyst, setAnalyst, placeholder, onAsk, stop }: {
  input: React.RefObject<HTMLTextAreaElement | null>; busy: boolean; wide: boolean; analyst: boolean; setAnalyst: (on: boolean) => void;
  placeholder: string; onAsk: (question: string) => void; stop: () => void;
}) {
  const [text, setText] = useState("");
  useEffect(() => {
    const box = input.current!;
    box.style.height = "auto";
    box.style.height = `${box.scrollHeight}px`;
  }, [text, input]);
  // Enter never stops a running question by accident: only the Stop button does.
  const send = () => { if (!busy && text.trim()) { onAsk(text.trim()); setText(""); } input.current?.focus(); };

  return (
    <div className="relative z-3 shrink-0 bg-background px-4 pb-4 before:pointer-events-none before:absolute before:inset-x-0 before:bottom-full before:h-8 before:bg-linear-to-t before:from-background sm:px-8">
      <form onSubmit={(e) => { e.preventDefault(); send(); }} className={cn("mx-auto max-w-[800px] rounded-[26px] border border-input bg-card p-3 shadow-raised transition-[border-color,box-shadow,max-width] duration-500 ease-join focus-within:border-ring focus-within:ring-4 focus-within:ring-ring/12", wide && "min-[1430px]:max-w-[1120px]")}>
        <textarea ref={input} rows={1} maxLength={1000} autoComplete="off" aria-label="Your question" placeholder={placeholder} value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }}
          className="type-body block max-h-40 w-full resize-none bg-transparent px-2 py-1 outline-none placeholder:text-muted-foreground" />
        <div className="mt-2 flex flex-wrap items-center justify-between gap-x-3">
          <label className="type-ui flex min-h-10 cursor-pointer items-center gap-2 px-2">
            <input type="checkbox" checked={analyst} onChange={(e) => setAnalyst(e.target.checked)} role="switch" className="relative h-[22px] w-[38px] shrink-0 cursor-pointer appearance-none rounded-pill bg-input transition-colors duration-300 before:absolute before:top-[3px] before:left-[3px] before:size-4 before:rounded-full before:bg-white before:transition-transform before:duration-300 before:ease-join checked:bg-primary checked:before:translate-x-4 dark:checked:before:bg-primary-foreground" />
            <span>Analyst mode <span className="type-small text-muted-foreground max-sm:hidden">adds up to two supporting views. A little slower.</span></span>
          </label>
          {busy ? <Button className="rounded-pill" onClick={stop}><Square aria-hidden="true" />Stop</Button>
            : <Button type="submit" variant="primary" disabled={!text.trim()} className="rounded-pill disabled:bg-muted disabled:text-muted-foreground disabled:opacity-100"><ArrowUp aria-hidden="true" />Ask</Button>}
        </div>
      </form>
    </div>
  );
}
