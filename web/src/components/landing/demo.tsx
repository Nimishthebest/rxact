import { useEffect, useState } from "react";
import { ArrowRight } from "lucide-react";
import { Source, Workings } from "@/components/chat/answer";
import { Prose } from "@/components/chat/prose";
import { Result } from "@/components/chat/result";
import { Mark } from "@/components/mark";
import { Button } from "@/components/ui/button";
import { chatUrl, type Part } from "@/lib/api";
import { useSeen } from "@/lib/motion";
import samples from "@/lib/sample-answers.json";
import { cn } from "@/lib/utils";

// Real results from the diabetes sample data, as /ask returned them, in the chat's own components.
const ANSWERS = [
  { short: "Share by region", text: "Glucavex’s market share ranges from 12.5% in the West to 25.2% in the Northeast." },
  { short: "Share by month", text: "Glucavex’s market share was 11.6% in January 2025 and 16.7% in December." },
  { short: "TRx by product", text: "Normaglyn had the most prescriptions in Q2 2026, with 1,948." },
];
const LETTER_MS = 22, THINK_MS = 650;

/** The product at work: the question is typed, then the answer comes in and its bars grow. */
export function Demo() {
  const [at, setAt] = useState(0);
  const [ref, seen] = useSeen<HTMLDivElement>("-25%");
  const part = samples[at].part as Part, question = samples[at].question;
  const [typed, setTyped] = useState(0);
  const [answered, setAnswered] = useState(false);
  useEffect(() => {
    if (!seen) return;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { setTyped(question.length); setAnswered(true); return; }
    setTyped(0); setAnswered(false);
    const typing = setInterval(() => setTyped((n) => Math.min(question.length, n + 1)), LETTER_MS);
    const done = setTimeout(() => { clearInterval(typing); setTyped(question.length); setAnswered(true); }, question.length * LETTER_MS + THINK_MS);
    return () => { clearInterval(typing); clearTimeout(done); };
  }, [seen, question]);

  return (
    <div ref={ref} className={cn("window-in mt-12 overflow-hidden rounded-lg border border-input bg-background shadow-raised md:mt-16", seen && "in")}>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-2 border-b bg-sidebar px-3 py-3 lg:px-5" role="group" aria-label="Pick a question">
        <span className="type-ui mr-3 flex items-center gap-2 font-semibold max-md:hidden"><Mark size={22} />Diabetes sample</span>
        {ANSWERS.map(({ short }, i) => (
          <button key={short} type="button" aria-pressed={i === at} onClick={() => setAt(i)}
            className={cn("type-ui min-h-11 rounded-md px-3 transition-colors hover:bg-accent sm:px-4", i === at && "bg-accent font-semibold text-accent-foreground")}>{short}</button>
        ))}
      </div>
      <div className="grid min-w-0 content-start gap-7 p-5 sm:p-8 lg:min-h-[690px] lg:p-12">
        <h3 className="max-w-[24em] justify-self-end rounded-[22px] rounded-br-md bg-primary px-5 py-3.5 text-[clamp(17px,1.9vw,23px)] leading-snug font-[600] text-primary-foreground">
          <span className="sr-only">{question}</span>
          <span aria-hidden="true">{question.slice(0, typed)}{typed < question.length && <span className="caret" />}<span className="opacity-0">{question.slice(typed)}</span></span>
        </h3>
        {answered ? (
          <div key={at} className="grow-in grid min-w-0 content-start gap-5 *:min-w-0 *:motion-safe:animate-rise">
            <div className="text-[clamp(22px,2.6vw,34px)] leading-[1.18] font-[650] tracking-[-0.02em] text-balance [&_p]:text-[length:inherit] [&_p]:leading-[inherit]"><Prose text={ANSWERS[at].text} /></div>
            <Source parts={[part]} />
            <figure className="grid gap-3 *:min-w-0"><Result part={part} /></figure>
            <Workings parts={[part]} />
          </div>
        ) : typed === question.length && <span className="loading-pill" />}
      </div>
      <div className="flex justify-end border-t bg-sidebar p-3 lg:px-5"><Button asChild variant="primary" className="max-sm:w-full"><a href={chatUrl("diabetes")}>Ask your own question<ArrowRight aria-hidden="true" /></a></Button></div>
    </div>
  );
}
