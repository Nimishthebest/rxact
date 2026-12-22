import { cn } from "@/lib/utils";

// One run each of evals/golden/diabetes.yaml on 22 December 2026: right answers among everyday (S) and harder (H, F) questions.
const GROUPS = [["Everyday questions", 24, 19, 24], ["Harder questions", 21, 13, 14]] as const;
const sum = (i: 1 | 2 | 3) => GROUPS[0][i] + GROUPS[1][i];
const ROWS = [...GROUPS, ["Overall accuracy", sum(1), sum(2), sum(3)] as const];
const percent = (right: number, of: number) => Math.round((100 * right) / of);
export const QUESTIONS = sum(1), ALONE = percent(sum(2), QUESTIONS), BOTH = percent(sum(3), QUESTIONS);

const CELL = "px-2 text-right sm:px-6 lg:px-10", OURS = "bg-stage text-stage-foreground";

/** How often each way of writing SQL was right. Our column is one dark panel through the table. */
export function Scores() {
  return (
    <table className="mt-12 w-full border-separate border-spacing-0 md:mt-16">
      <caption className="sr-only">Share of right answers out of {QUESTIONS} test questions</caption>
      <thead className="type-ui align-middle">
        <tr>
          <td />
          <th scope="col" className={cn(CELL, "py-5 font-semibold")}>GenAI SQL alone</th>
          <th scope="col" className={cn(CELL, OURS, "rounded-t-[20px] py-5 font-semibold sm:rounded-t-[32px]")}>Compiler, with GenAI <br className="max-sm:hidden" />as fallback</th>
          <th scope="col" className="py-5 pl-2 text-right font-semibold">Gain in points</th>
        </tr>
      </thead>
      <tbody>
        {ROWS.map(([name, of, alone, both], i) => {
          const total = i === GROUPS.length, line = cn("border-t-2", total ? "border-coral-foreground" : "border-coral-foreground/25");
          const number = cn("leading-none font-[650] tracking-[-0.045em]", total ? "py-6 text-[clamp(30px,7.4vw,112px)] md:py-8" : "py-5 text-[clamp(24px,5vw,72px)] md:py-6");
          return (
            <tr key={name}>
              <th scope="row" className={cn(line, "pr-2 text-left text-[clamp(15px,2.3vw,32px)] leading-tight tracking-[-0.02em]", total ? "font-bold" : "font-semibold")}>{name}</th>
              <td className={cn(line, CELL, number)}>{percent(alone, of)}%</td>
              <td className={cn("border-t-2 border-stage-line", CELL, OURS, number, total && "rounded-b-[20px] text-coral sm:rounded-b-[32px]")}>{percent(both, of)}%</td>
              <td className={cn(line, "pl-2 text-right text-[clamp(18px,3.6vw,52px)] leading-none font-[650] tracking-[-0.04em]")}>+{percent(both, of) - percent(alone, of)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
