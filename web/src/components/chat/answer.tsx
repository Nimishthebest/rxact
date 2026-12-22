import { useEffect, useState } from "react";
import { ArrowRight, BadgeCheck, ChevronRight, CircleSlash, Sparkles } from "lucide-react";
import { Prose } from "@/components/chat/prose";
import { CopyButton, Result, worthShowing } from "@/components/chat/result";
import { Problem } from "@/components/problem";
import { Button } from "@/components/ui/button";
import type { Part } from "@/lib/api";
import type { Turn } from "@/lib/chats";
import { cn } from "@/lib/utils";

const KIND: Record<string, string> = { refuse: "This data can’t answer that", unsupported: "This data can’t answer that", failed: "No answer this time" };

/** One question and its answer: the sentence, the result, then where it came from. */
export function Answer({ turn, dataset, busy, again }: { turn: Turn; dataset: string; busy: boolean; again: (analyst: boolean) => void }) {
  const { reply, error, started } = turn;
  const tryAgain = <Button className="justify-self-start" disabled={busy} onClick={() => again(turn.analyst)}>Try again</Button>;
  const shown = reply?.parts.filter(worthShowing) ?? [];
  return (
    <article id={turn.id} className="grid content-start gap-6 py-8 last:min-h-[100cqh] *:min-w-0">
      <h2 className="type-body max-w-[85%] justify-self-end rounded-[22px] rounded-br-[6px] bg-accent px-5 py-3 font-semibold text-accent-foreground wrap-anywhere motion-safe:animate-rise">{turn.question}</h2>
      {started ? <Waiting since={started} loading={turn.loading ? dataset : ""} /> : (
        <>
          {error && <><Problem>{error}</Problem>{tryAgain}</>}
          {reply && (
            <div className="arrive grid gap-6 *:min-w-0">
              {reply.understood_as && <p className="type-ui font-normal text-muted-foreground">Understood as: <b className="text-foreground">{reply.understood_as}</b></p>}
              {reply.parts.length > 0 && <Source parts={reply.parts} />}
              <div className="grid gap-3">
                {KIND[reply.status] && <p className="type-ui font-semibold text-muted-foreground">{KIND[reply.status]}</p>}
                <Prose text={reply.answer} />
              </div>
              {reply.status === "failed" && !error && tryAgain}
              {shown.map((part, i) => (
                <figure key={i} className="grid gap-3 *:min-w-0">
                  {shown.length > 1 && <figcaption className="type-subheading">{part.question}
                    {part.role === "supporting" && <span className="type-small block text-muted-foreground">Added by analyst mode: {part.purpose ?? "supporting view"}</span>}</figcaption>}
                  <Result part={part} />
                </figure>
              ))}
              {reply.suggestion && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-muted py-3 pr-3 pl-5">
                  <p className="type-ui min-w-[200px] flex-1 font-normal">{reply.suggestion}</p>
                  <Button className="rounded-pill" disabled={busy} onClick={() => again(true)}>Run with analyst mode</Button>
                </div>
              )}
              {reply.parts.length > 0 && <Workings parts={reply.parts} />}
            </div>
          )}
        </>
      )}
      <p role="status" className="sr-only">{started ? "Working on your question" : error ? "" : "Answer ready"}</p>
    </article>
  );
}

function Waiting({ since, loading }: { since: number; loading: string }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer); }, []);
  const seconds = Math.max(0, Math.round((now - since) / 1000));
  return (
    <div className="grid gap-6 motion-safe:animate-rise">
    <p className="type-ui flex items-center gap-3 font-normal text-muted-foreground"><span className="loading-pill shrink-0" />
      <span>{loading ? `Loading the ${loading} files first. This happens once and takes about 15 seconds.` : "Working on it."} {seconds} s</span></p>
    <div aria-hidden="true" className="dot-bars grid gap-3">{[92, 78, 64, 52, 43].map((w, i) => <i key={w} style={{ width: `${w}%`, animationDelay: `${i * 0.12}s` }} />)}</div>
    </div>
  );
}

/** Who built the SQL. The compiler always gets the question first; the AI writes SQL only when no approved metric covers it. */
export function Source({ parts }: { parts: Part[] }) {
  const written = parts.filter((p) => p.source === "fallback").length;
  const pill = "inline-flex items-center gap-1.5 rounded-pill px-3 py-1 font-semibold [&_svg]:size-4 [&_svg]:shrink-0";
  const compiled = <span className={cn(pill, "bg-approved-soft text-approved")}><BadgeCheck aria-hidden="true" />Built by the compiler</span>;
  const byAI = <span className={cn(pill, "bg-caution-soft text-caution")}><Sparkles aria-hidden="true" />SQL written by AI</span>;
  return (
    <p className="type-small flex flex-wrap items-center gap-2">
      {!written ? compiled : written < parts.length ? <>{compiled}<span className="text-muted-foreground">and</span>{byAI}</>
        : <><span className={cn(pill, "bg-muted text-muted-foreground")}><CircleSlash aria-hidden="true" />Not covered by your metrics</span><ArrowRight aria-label="so" className="size-4 text-muted-foreground" />{byAI}</>}
    </p>
  );
}

export function Workings({ parts }: { parts: Part[] }) {
  return (
    <details className="group rounded-lg border open:pb-5">
      <summary className="type-ui flex min-h-12 rounded-lg px-4 transition-colors hover:bg-accent sm:px-5 cursor-pointer list-none flex-wrap items-center gap-x-3 gap-y-1 [&::-webkit-details-marker]:hidden">
        <span className="flex items-center gap-1 text-muted-foreground"><ChevronRight className="size-4 transition-transform group-open:rotate-90" aria-hidden="true" />How this was worked out</span>
      </summary>
      {parts.map((part, i) => (
        <section key={i} className="mt-3 grid gap-4 px-4 *:min-w-0 sm:px-6">
          {parts.length > 1 && <h3 className="type-subheading">{part.question}</h3>}
          {part.explain.length > 0 && <dl className="type-ui divide-y font-normal">{part.explain.map((f) => (
            <div key={f.label} className="grid gap-x-4 py-2 sm:grid-cols-[200px_1fr]"><dt className="text-muted-foreground">{f.label}</dt><dd className="wrap-anywhere">{f.value}</dd></div>
          ))}</dl>}
          {part.assumptions.length > 0 && <div className="grid gap-2"><h4 className="type-ui font-semibold">Assumptions the AI made</h4>
            <ul className="type-ui grid list-disc gap-1 pl-5 font-normal">{part.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></div>}
          <div className="overflow-hidden rounded-md border">
            <div className="type-ui flex items-center justify-between border-b bg-muted py-1 pr-1 pl-4 font-semibold">SQL that ran<CopyButton text={part.sql}>Copy SQL</CopyButton></div>
            <pre tabIndex={0} className="type-sql max-h-[420px] overflow-auto p-4">{part.sql}</pre>
          </div>
        </section>
      ))}
    </details>
  );
}
