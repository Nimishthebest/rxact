import type { CSSProperties } from "react";
import { useSeen } from "@/lib/motion";
import { cn } from "@/lib/utils";

// One run each of evals/golden/diabetes.yaml on 22 December 2026: right answers among everyday (S) and harder (H, F) questions.
const GROUPS = [["everyday", 24], ["harder", 21]] as const;
const SCORES = [["AI writing SQL on its own", [19, 13]], ["This system", [24, 14]]] as const;
export const QUESTIONS = GROUPS[0][1] + GROUPS[1][1];

/** One capsule per test question, standing in a row: filled when the answer was right. */
export function Scores() {
  const [ref, seen] = useSeen<HTMLDivElement>("-20%");
  return (
    <div ref={ref} className="mt-12 grid gap-12 md:mt-16 md:gap-14">
      {SCORES.map(([label, right], row) => (
        <div key={label} role="img" aria-label={`${label}: ${right[0] + right[1]} of ${QUESTIONS} right. ${GROUPS.map(([name, all], g) => `${right[g]} of ${all} ${name}`).join(", ")}.`} className="grid items-end gap-x-10 gap-y-5 md:grid-cols-[210px_1fr]">
          <p className="flex items-baseline gap-4 md:block"><b className="block text-[clamp(76px,10vw,136px)] leading-[0.85] tracking-[-0.055em]">{right[0] + right[1]}</b><span className="type-ui mt-3 block">{label}</span></p>
          <div className="grid gap-x-8 gap-y-6 md:grid-cols-[24fr_21fr]">
            {GROUPS.map(([name, all], g) => (
              <div key={name} className="grid gap-3">
                <div style={{ "--n": all } as CSSProperties} className="grid grid-cols-12 gap-x-[5px] gap-y-2 md:grid-cols-[repeat(var(--n),1fr)]">
                  {Array.from({ length: all }, (_, i) => (
                    <i key={i} className="h-12 overflow-hidden rounded-pill border-[1.5px] border-coral-foreground/45 md:h-[clamp(96px,11vw,148px)]">
                      {i < right[g] && <i className={cn("stand-up block size-full bg-coral-foreground", seen && "in")} style={{ transitionDelay: `${row * 260 + (g * GROUPS[0][1] + i) * 24}ms` }} />}
                    </i>
                  ))}
                </div>
                <p className="type-ui"><b>{right[g]} of {all}</b> {name}</p>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
