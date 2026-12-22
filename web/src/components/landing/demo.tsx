import { useState } from "react";
import { ArrowRight } from "lucide-react";
import { Source, Workings } from "@/components/chat/answer";
import { Prose } from "@/components/chat/prose";
import { Result } from "@/components/chat/result";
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

export function Demo() {
  const [at, setAt] = useState(0);
  const [ref, seen] = useSeen<HTMLDivElement>();
  const part = samples[at].part as Part;
  return (
    <div ref={ref} className={cn("reveal mt-12 grid overflow-hidden rounded-lg border border-input bg-background shadow-raised lg:grid-cols-[300px_1fr]", seen && "in")}>
      <div className="flex flex-col border-b bg-sidebar p-3 lg:border-r lg:border-b-0 lg:p-4">
        <p className="type-small px-3 py-2 text-muted-foreground">Pick a question</p>
        <ul className="grid gap-1 max-lg:grid-cols-3">
          {samples.map(({ question }, i) => (
            <li key={question}>
              <button type="button" aria-pressed={i === at} onClick={() => setAt(i)}
                className={cn("type-ui size-full min-h-11 rounded-md px-3 py-2.5 text-left transition-colors hover:bg-accent max-lg:text-center", i === at && "bg-accent font-semibold text-accent-foreground")}>
                <span className="max-lg:hidden">{question}</span><span className="lg:hidden">{ANSWERS[i].short}</span>
              </button>
            </li>
          ))}
        </ul>
        <Button asChild className="mt-auto max-lg:hidden"><a href={chatUrl("diabetes")}>Ask your own question<ArrowRight aria-hidden="true" /></a></Button>
      </div>
      <div key={at} className="grid min-w-0 content-start gap-5 p-5 *:min-w-0 *:motion-safe:animate-rise sm:p-8 lg:min-h-[640px]">
        <h3 className="type-heading">{part.question}</h3>
        <Source parts={[part]} />
        <Prose text={ANSWERS[at].text} />
        <figure className="grid gap-3 *:min-w-0"><Result part={part} /></figure>
        <Workings parts={[part]} />
      </div>
      <div className="border-t p-4 lg:hidden"><Button asChild className="w-full"><a href={chatUrl("diabetes")}>Ask your own question<ArrowRight aria-hidden="true" /></a></Button></div>
    </div>
  );
}
