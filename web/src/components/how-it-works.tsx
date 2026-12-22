import { useState } from "react";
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
        <span aria-hidden="true" className="block h-[18px] rounded-r-[4px] bg-chart-1" style={{ width: `${(100 * share) / REGIONS[0][1]}%` }} />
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

const STEPS: { who: keyof typeof WHO; title: string; text: string; result: React.ReactNode }[] = [
  { who: "AI", title: "The question is read", text: "Haiku picks from your approved list. It writes no SQL and sees no numbers.",
    result: <Facts rows={[["Measure", "TRx market share"], ["Split by", "Region"], ["From", "1 April 2026"], ["To", "30 June 2026"]]} /> },
  { who: "You", title: "Your definition is looked up", text: "The semantic layer you approved says what “market share” means here.",
    result: <Facts rows={[["Metric", "TRx market share"], ["Means", "Glucavex prescriptions as a share of every prescription in the market"], ["Calculated as", "Glucavex TRx divided by TRx"]]} /> },
  { who: "Code", title: "The SQL is built", text: "Plain code turns the definition into SQL. Same definition in, same SQL out.",
    result: <pre tabIndex={0} className="type-sql max-h-[380px] overflow-auto">{SQL}</pre> },
  { who: "Code", title: "The database answers", text: "DuckDB runs it, locked to reading.", result: <Bars /> },
  { who: "AI", title: "The answer is written", text: "Haiku turns the finished table into a sentence. The numbers are already set.",
    result: <p className="type-title text-[26px] sm:text-[32px]">Glucavex’s share ranges from 12.5% in the West to 25.2% in the Northeast.</p> },
];

export function HowItWorks() {
  const [step, setStep] = useState(0);
  return (
    <div className="mt-12 grid gap-8 lg:grid-cols-[5fr_7fr]">
      <ol>
        {STEPS.map(({ who, title, text }, i) => (
          <li key={title}>
            <button type="button" aria-current={i === step ? "step" : undefined} onClick={() => setStep(i)}
              className={cn("grid w-full grid-cols-[58px_1fr] gap-4 rounded-md border border-transparent p-4 text-left transition-colors", i === step ? "border-border bg-background" : "hover:bg-accent")}>
              <span className={cn("type-small self-start justify-self-start rounded-pill px-2.5 py-0.5 font-semibold", WHO[who])}>{who}</span>
              <span className="grid gap-0.5"><b className="type-subheading">{title}</b><span className="type-ui text-muted-foreground">{text}</span></span>
            </button>
          </li>
        ))}
      </ol>
      <div aria-live="polite" className="grid min-w-0 items-center rounded-lg border bg-background p-4 sm:p-8 lg:min-h-[440px]"><div className="min-w-0">{STEPS[step].result}</div></div>
    </div>
  );
}
