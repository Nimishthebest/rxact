import { useEffect, useState } from "react";
import { Pause, Play } from "lucide-react";
import { Architecture, Layers, type Node } from "@/components/landing/architecture";
import { Button } from "@/components/ui/button";
import { useSeen } from "@/lib/motion";
import { cn } from "@/lib/utils";

// One real question on the diabetes sample data, as each step of the pipeline produced it.
const SQL = `WITH "rx_weekly_agg" AS (
  SELECT
    "territory_alignment"."region" AS "region",
    SUM("rx_weekly"."trx") FILTER(WHERE
      "product_master"."is_promoted_brand" = 'Y') AS "brand_trx",
    SUM("rx_weekly"."trx") AS "trx"
  FROM "rx_weekly"
  JOIN "hcp_master"
    ON "rx_weekly"."hcp_id" = "hcp_master"."hcp_id"
  JOIN "territory_alignment"
    ON "hcp_master"."territory_id" = "territory_alignment"."territory_id"
  JOIN "product_master"
    ON "rx_weekly"."product_id" = "product_master"."product_id"
  WHERE
    CAST("rx_weekly"."week_ending_date" AS DATE) BETWEEN CAST('2026-04-01' AS DATE) AND CAST('2026-06-30' AS DATE)
  GROUP BY
    1
)
SELECT
  "region",
  "brand_trx" * 1.0 / NULLIF("trx", 0) AS "market_share"
FROM "rx_weekly_agg"
ORDER BY
  "region"`;
const REGIONS = [["Northeast", 25.2], ["Midwest", 21.9], ["Southeast", 18.0], ["South Central", 14.8], ["West", 12.5]] as const;

const Facts = ({ rows }: { rows: [string, string][] }) => (
  <dl className="type-ui divide-y">
    {rows.map(([k, v]) => <div key={k} className="grid grid-cols-[110px_1fr] gap-4 py-3 sm:grid-cols-[130px_1fr]"><dt className="text-muted-foreground">{k}</dt><dd className="font-semibold">{v}</dd></div>)}
  </dl>
);

const Bars = () => (
  <ul className="type-ui grid" aria-label="TRx market share, Q2 2026">
    {REGIONS.map(([region, share]) => (
      <li key={region} className="grid min-h-9 grid-cols-[100px_1fr_56px] items-center gap-3">
        <span>{region}</span>
        <span aria-hidden="true" className="block h-[18px] origin-left rounded-r-[4px] bg-chart-1 motion-safe:animate-[grow_.9s_cubic-bezier(.16,1,.3,1)_both]" style={{ width: `${(100 * share) / REGIONS[0][1]}%` }} />
        <b className="text-right">{share.toFixed(1)}%</b>
      </li>
    ))}
  </ul>
);

const WHO = {
  AI: "bg-coral text-coral-foreground",
  You: "bg-foreground text-background",
  Code: "border border-input bg-muted",
};

const STEPS: { who: keyof typeof WHO; lit: Node[]; title: string; text: string; result: React.ReactNode }[] = [
  { who: "AI", lit: ["ask", "read"], title: "The question is read", text: "Haiku picks from your approved list. It writes no SQL and sees no numbers.",
    result: <Facts rows={[["Measure", "TRx market share"], ["Split by", "Region"], ["From", "1 April 2026"], ["To", "30 June 2026"]]} /> },
  { who: "You", lit: ["layer", "read"], title: "Your definition is looked up", text: "The semantic layer you approved says what “market share” means here.",
    result: <Facts rows={[["Metric", "TRx market share"], ["Means", "Glucavex prescriptions as a share of every prescription in the market"], ["Calculated as", "Glucavex TRx divided by TRx"]]} /> },
  { who: "Code", lit: ["read", "compile"], title: "The SQL is built", text: "Plain code turns the definition into SQL. Same definition in, same SQL out.",
    result: <pre tabIndex={0} className="type-sql max-h-[230px] max-lg:max-h-[380px] overflow-auto">{SQL}</pre> },
  { who: "Code", lit: ["compile", "check", "run", "files"], title: "The database answers", text: "The SQL is checked to be read-only, then DuckDB runs it on your files.", result: <Bars /> },
  { who: "AI", lit: ["run", "answer"], title: "The answer is written", text: "Haiku turns the finished table into a sentence. The numbers are already set.",
    result: <p className="type-title max-w-[22em] text-[26px] sm:text-[38px]">Glucavex’s share ranges from 12.5% in the West to 25.2% in the Northeast.</p> },
];

const STEP_MS = 2600;

/** The diagram, and one real question going through it: each step lights its part and shows what came out. */
export function HowItWorks() {
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [ref, seen] = useSeen<HTMLDivElement>("-35%");
  useEffect(() => { if (seen && !matchMedia("(prefers-reduced-motion: reduce)").matches) setPlaying(true); }, [seen]);   // once, by itself
  useEffect(() => {
    if (!playing) return;
    const timer = setTimeout(() => (step < STEPS.length - 1 ? setStep(step + 1) : setPlaying(false)), STEP_MS);
    return () => clearTimeout(timer);
  }, [playing, step]);
  const play = () => { if (!playing && step === STEPS.length - 1) setStep(0); setPlaying(!playing); };

  return (
    <div ref={ref} className="mt-12 md:mt-16">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h3 className="type-heading">“What is Glucavex market share by region in Q2 2026?”</h3>
        <Button onClick={play}>{playing ? <Pause aria-hidden="true" /> : <Play aria-hidden="true" />}{playing ? "Pause" : "Play all five steps"}</Button>
      </div>
      <div className="mt-8 lg:mt-4"><Architecture lit={STEPS[step].lit} /></div>
      <ol className="mt-10 grid gap-1.5 lg:mt-6 lg:grid-cols-5">
        {STEPS.map(({ who, title, text, result }, i) => (
          <li key={title}>
            <button type="button" aria-current={i === step ? "step" : undefined} onClick={() => { setPlaying(false); setStep(i); }}
              className={cn("relative grid size-full content-start gap-2 overflow-hidden rounded-md p-4 text-left transition-colors max-lg:grid-cols-[58px_1fr] lg:pb-6", i === step ? "bg-stage-line/60" : "hover:bg-stage-line/35")}>
              {i === step && playing && <span aria-hidden="true" className="absolute inset-x-0 bottom-0 h-[3px] origin-left animate-[grow_2.6s_linear_both] bg-coral" />}
              <span className={cn("type-small self-start justify-self-start rounded-pill px-2.5 py-0.5 font-semibold", WHO[who])}>{who}</span>
              <span className="grid content-start gap-1"><b className="type-subheading leading-tight">{title}</b><span className="type-ui font-normal text-muted-foreground">{text}</span></span>
            </button>
            {i === step && <div className="px-4 py-5 motion-safe:animate-rise lg:hidden">{result}</div>}
          </li>
        ))}
      </ol>
      <div className="mt-1.5 grid min-w-0 items-center rounded-md bg-background p-10 max-lg:hidden lg:h-[300px]"><div key={step} className="min-w-0 motion-safe:animate-rise">{STEPS[step].result}</div></div>
      <p className="type-ui mt-6 font-normal text-muted-foreground">If your data can’t answer the question, it says so or asks what you meant.</p>
      <Layers />
    </div>
  );
}
