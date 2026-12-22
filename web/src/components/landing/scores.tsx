import { useSeen } from "@/lib/motion";
import { cn } from "@/lib/utils";

export const QUESTIONS = 31;
const SCORES = [
  { label: "AI writing SQL on its own", right: 16, fill: "bg-chart-2" },
  { label: "This system", right: 24, fill: "bg-chart-1" },
];

/** One capsule per test question, filled one after the other when it was right. */
export function Scores() {
  const [ref, seen] = useSeen<HTMLDivElement>();
  return (
    <div ref={ref} className="grid gap-10">
      {SCORES.map(({ label, right, fill }) => (
        <div key={label} role="img" aria-label={`${label}: ${right} of ${QUESTIONS} right`}>
          <p className="type-ui flex items-baseline gap-3"><b className="text-[72px] leading-none tracking-[-0.04em]">{right}</b>{label}</p>
          <div className="mt-4 grid grid-cols-[repeat(16,1fr)] gap-x-1.5 gap-y-2">
            {Array.from({ length: QUESTIONS }, (_, i) => (
              <i key={i} className="h-4 overflow-hidden rounded-pill border bg-muted">
                {i < right && <i className={cn("fill-up block size-full rounded-pill", fill, seen && "in")} style={{ transitionDelay: `${i * 35}ms` }} />}
              </i>
            ))}
          </div>
        </div>
      ))}
      <p className="type-small text-muted-foreground">Diabetes sample data, December 2026.</p>
    </div>
  );
}
