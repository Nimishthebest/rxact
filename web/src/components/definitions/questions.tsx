import { useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { Autofill } from "@/components/definitions/autofill";
import { useWork } from "@/components/definitions/parts";
import { Problem } from "@/components/problem";
import { Button } from "@/components/ui/button";
import type { Question } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Only the answers they changed, by question. */
export type Answers = Record<string, string>;

/** The draft's open questions, one at a time: pick an answer or write your own, then check them all together. */
export function Questions({ dataset, questions, answers, setAnswers, error, onDraft, onDone }: {
  dataset: string; questions: Question[]; answers: Answers; setAnswers: Dispatch<SetStateAction<Answers>>; error: string | null;
  onDraft: (body: { answers: Question[] }) => Promise<void>; onDone: () => void;
}) {
  const [at, setAt] = useState(error ? questions.length : 0);           // questions.length = the check at the end
  const { working, problem, run } = useWork();
  const heading = useRef<HTMLHeadingElement>(null), moved = useRef(false);
  const go = (to: number) => { moved.current = true; setAt(to); };
  useEffect(() => { if (moved.current) heading.current?.focus(); }, [at]);

  const answerTo = (q: Question) => answers[q.question] ?? q.assumed;
  // empty or back to what the draft assumed = no change
  const answer = (q: Question, text: string) => setAnswers(({ [q.question]: _, ...others }) => (!text.trim() || text === q.assumed ? others : { ...others, [q.question]: text }));
  const changed = questions.filter((q) => q.question in answers).length;
  const shown = problem || error;

  if (at < questions.length) {
    const q = questions[at];
    return (
      <div className="grid gap-8">
        <div className="grid gap-3">
          <p className="type-ui text-muted-foreground">Question {at + 1} of {questions.length}</p>
          <div aria-hidden="true" className="flex gap-1">{questions.map((x, i) => <span key={x.question} className={cn("h-1.5 flex-1 rounded-pill transition-colors duration-300", i <= at ? "bg-coral" : "bg-muted")} />)}</div>
        </div>
        <div key={at} className="grid gap-6 motion-safe:animate-rise">
          <h1 ref={heading} tabIndex={-1} className="type-heading outline-none">{q.question}</h1>
          <Choices dataset={dataset} question={q} value={answerTo(q)} onChange={(text) => answer(q, text)} />
        </div>
        <div className="flex items-center gap-3">
          {at > 0 && <Button variant="ghost" onClick={() => go(at - 1)}><ArrowLeft aria-hidden="true" />Back</Button>}
          <Button variant="primary" className="ml-auto" onClick={() => go(at + 1)}>{at + 1 < questions.length ? "Next question" : "Check my answers"}<ArrowRight aria-hidden="true" /></Button>
        </div>
      </div>
    );
  }
  return (
    <div className="grid gap-8 motion-safe:animate-rise">
      <div className="grid gap-2">
        <h1 ref={heading} tabIndex={-1} className="type-title outline-none max-sm:text-[30px]">Your answers</h1>
        <p className="type-body text-muted-foreground">{changed ? `You changed ${changed} of ${questions.length}. The draft needs an update to use ${changed === 1 ? "it" : "them"}.` : "The draft already uses all of these, so there’s nothing to update."}</p>
      </div>
      <ul className="divide-y border-y">
        {questions.map((q, i) => (
          <li key={q.question} className="flex items-start justify-between gap-4 py-4">
            <div className="grid min-w-0 gap-1">
              <p className="type-ui font-normal text-muted-foreground">{q.question}</p>
              <p className="type-body font-semibold wrap-anywhere">{answerTo(q)}</p>
              {q.question in answers && <p className="type-small text-berry dark:text-primary">Changed</p>}
            </div>
            <Button variant="ghost" aria-label={`Change the answer to: ${q.question}`} onClick={() => go(i)}>Change</Button>
          </li>
        ))}
      </ul>
      {shown && <Problem>{shown}</Problem>}
      {changed ? (
        <div className="grid justify-items-start gap-2">
          <Button variant="primary" disabled={working} onClick={() => run(() => onDraft({ answers: questions.map((q) => ({ ...q, assumed: answerTo(q).trim() })) }))}>Update the definitions</Button>
          <p className="type-small text-muted-foreground">Claude rewrites the draft, which takes a minute or two. Names and meanings you edited are kept.</p>
        </div>
      ) : <Button variant="primary" className="justify-self-start" onClick={onDone}>Look at the metrics<ArrowRight aria-hidden="true" /></Button>}
    </div>
  );
}

function Choices({ dataset, question: q, value, onChange }: { dataset: string; question: Question; value: string; onChange: (text: string) => void }) {
  const options = [...new Set([q.assumed, ...q.other_answers])];
  const [own, setOwn] = useState(!options.includes(value));
  const row = (label: string, checked: boolean, pick: () => void, note?: string) => (
    <label key={label} className={cn("flex min-h-12 cursor-pointer items-start gap-3 rounded-md border px-4 py-3 transition-colors hover:bg-accent has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ring", checked ? "border-ring bg-accent" : "border-input")}>
      <input type="radio" name="answer" checked={checked} onChange={pick} className="mt-1 size-4 shrink-0 accent-primary outline-none" />
      <span className="type-body min-w-0 wrap-anywhere">{label}{note && <span className="type-small block text-muted-foreground">{note}</span>}</span>
    </label>
  );
  return (
    <fieldset className="grid gap-2">
      <legend className="sr-only">{q.question}</legend>
      {options.map((o) => row(o, !own && value === o, () => { setOwn(false); onChange(o); }, o === q.assumed ? "What the draft uses now" : undefined))}
      {row("Something else", own, () => { setOwn(true); onChange(""); })}
      {own && <div className="pt-1"><Autofill id="own-answer" dataset={dataset} box="answer" about={q.question} maxLength={600} rows={2} autoFocus value={options.includes(value) ? "" : value} onChange={onChange}
        placeholder="Write it in your own words" hint="Pause while typing to get a suggestion. Left empty, the draft’s answer stays." /></div>}
    </fieldset>
  );
}
