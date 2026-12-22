import { useSeen } from "@/lib/motion";
import { cn } from "@/lib/utils";

export const QUESTIONS = 31;
const SCORES = [["AI writing SQL on its own", 16], ["This system", 24]] as const;

/** One capsule per test question, standing in a row: filled when the answer was right. */
export function Scores() {
  const [ref, seen] = useSeen<HTMLDivElement>("-20%");
  return (
    <div ref={ref} className="mt-12 grid gap-12 md:mt-16 md:gap-14">
      {SCORES.map(([label, right], row) => (
        <div key={label} role="img" aria-label={`${label}: ${right} of ${QUESTIONS} right`} className="grid items-end gap-x-10 gap-y-4 md:grid-cols-[210px_1fr]">
          <p className="flex items-baseline gap-4 md:block"><b className="block text-[clamp(76px,10vw,136px)] leading-[0.85] tracking-[-0.055em]">{right}</b><span className="type-ui mt-3 block">{label}</span></p>
          <div className="grid grid-cols-[repeat(16,1fr)] gap-x-[5px] gap-y-2 md:grid-cols-[repeat(31,1fr)] md:gap-x-1.5">
            {Array.from({ length: QUESTIONS }, (_, i) => (
              <i key={i} className="h-14 overflow-hidden rounded-pill border-[1.5px] border-coral-foreground/45 md:h-[clamp(96px,11vw,148px)]">
                {i < right && <i className={cn("stand-up block size-full bg-coral-foreground", seen && "in")} style={{ transitionDelay: `${row * 260 + i * 34}ms` }} />}
              </i>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
