import { useSeen } from "@/lib/motion";
import { cn } from "@/lib/utils";

const FACTS = [
  ["The problem", "Teams count the same metric in different ways, and GenAI on its own can write a different query each time."],
  ["Who it’s for", "Brand, sales and market access teams who track prescriptions, payers and rep calls."],
  ["The idea", "People approve each definition once. Each question tries the compiler first, and GenAI writes SQL only as a fallback."],
  ["The result", "All 24 everyday test questions right, where AI writing the SQL alone missed 5."],
];

/** What the project is, in the order someone would ask. */
export function About() {
  return (
    <dl className="mt-12 grid gap-9 md:mt-16 md:gap-12">{FACTS.map(([name, text]) => <Fact key={name} name={name} text={text} />)}</dl>
  );
}

function Fact({ name, text }: { name: string; text: string }) {
  const [ref, seen] = useSeen<HTMLDivElement>("-14%");
  return (
    <div ref={ref} className={cn("reveal grid gap-x-10 gap-y-1.5 sm:grid-cols-[130px_1fr]", seen && "in")}>
      <dt className="type-subheading text-muted-foreground sm:pt-1.5">{name}</dt>
      <dd className="text-[clamp(21px,2.3vw,31px)] leading-[1.22] font-[600] tracking-[-0.02em] text-pretty">{text}</dd>
    </div>
  );
}

const STACK = [
  ["GenAI", "Claude Haiku, Claude Sonnet", "Haiku reads questions and writes insights. Sonnet drafts definitions and backs up the compiler."],
  ["Orchestration", "LangGraph, LangChain", "Moves each question through its steps."],
  ["SQL and data", "sqlglot, DuckDB", "Builds, checks and runs every query."],
  ["Backend", "Python, FastAPI", "Serves the app and its API."],
  ["Frontend", "React, TypeScript, Tailwind CSS", "Pages, charts and the WebGL dots."],
  ["Testing", "MLflow, pytest", "Scores each change against answers checked by hand."],
];

export function Stack() {
  const [ref, seen] = useSeen<HTMLDListElement>("-18%");
  return (
    <dl ref={ref} className={cn("join mt-12 border-b md:mt-16", seen && "in")}>
      {STACK.map(([layer, tools, use], i) => (
        <div key={layer} style={{ transitionDelay: `${i * 70}ms` }} className="grid gap-x-8 gap-y-1 border-t py-5 md:grid-cols-[150px_1.25fr_1fr] md:items-baseline md:py-6">
          <dt className="type-ui text-muted-foreground">{layer}</dt>
          <dd className="text-[clamp(22px,2.5vw,34px)] leading-tight font-[650] tracking-[-0.03em]">{tools}</dd>
          <dd className="type-ui font-normal text-muted-foreground">{use}</dd>
        </div>
      ))}
    </dl>
  );
}
