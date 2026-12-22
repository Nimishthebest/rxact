import { ArrowRight, ChartBar, ChartLine, GitCompareArrows, ListOrdered } from "lucide-react";
import { Dots } from "@/components/landing/dots/dots";
import type { Dataset } from "@/lib/api";

const FIGURES: Record<string, string> = { diabetes: "capsule", immunology: "dna" };           // uploaded data: the bottle
const KINDS = [[/\b(monthly|weekly|quarterly|over time|trend)\b/i, ChartLine], [/\b(top|bottom|most|highest|lowest)\b/i, ListOrdered], [/\b(compare[ds]?|versus|vs)\b/i, GitCompareArrows]] as const;
const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const readable = (text: string) => text.replace(/\b\d{4}-\d\d-\d\d\b/g, (d) => (isNaN(Date.parse(d)) ? d : day.format(new Date(d))));

/** Before the first question. The dots re-form when another dataset is picked. */
export function Start({ dataset, examples, onAsk }: { dataset: Dataset; examples: string[]; onAsk: (question: string) => void }) {
  return (
    <div className="mx-auto grid min-h-[100cqh] max-w-[800px] content-center gap-x-12 py-8 @min-[1040px]:max-w-[1120px] @min-[1040px]:grid-cols-[1fr_400px] @min-[1040px]:items-center">
      <Dots />
      <div data-figure={FIGURES[dataset.name] ?? "bottle"} aria-hidden="true" className="h-[170px] w-full max-w-[300px] justify-self-center @min-[1040px]:order-2 @min-[1040px]:h-[min(76cqh,560px)] @min-[1040px]:max-w-none" />
      <div className="relative z-2 min-w-0">
        <h1 className="text-[clamp(32px,4.2vw,56px)] leading-[1.03] font-[650] tracking-[-0.035em] text-balance">Ask the {dataset.name.replaceAll("_", " ")} data a question</h1>
        <p className="type-body mt-4 max-w-[36em] text-muted-foreground">{readable(dataset.description)}</p>
        {examples.length > 0 && <h2 className="type-ui mt-8 mb-1 text-muted-foreground">Try one of these</h2>}
        <ul className="border-b">{examples.map((q) => {
          const Icon = KINDS.find(([words]) => words.test(q))?.[1] ?? ChartBar;
          return (
            <li key={q} className="border-t"><button type="button" onClick={() => onAsk(q)}
              className="group type-body flex min-h-14 w-full items-center gap-4 rounded-md py-3 text-left font-[560] transition-[padding,background-color,color] duration-300 ease-join hover:bg-accent hover:px-4 hover:text-accent-foreground focus-visible:px-4">
              <Icon className="size-5 shrink-0 text-primary" aria-hidden="true" /><span className="min-w-0 flex-1">{q}</span>
              <ArrowRight className="size-5 shrink-0 text-muted-foreground transition-[translate,color] duration-300 group-hover:translate-x-1 group-hover:text-primary" aria-hidden="true" />
            </button></li>
          );
        })}</ul>
      </div>
    </div>
  );
}
