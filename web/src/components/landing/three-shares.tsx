import { useBeat } from "@/lib/motion";
import { cn } from "@/lib/utils";

// All three calculated from the diabetes sample data, Q2 2026.
const SHARES = [
  { share: 18.2, name: "Whole market", of: "of all prescriptions in the market" },
  { share: 37.2, name: "Its drug class", of: "of prescriptions in its own drug class" },
  { share: 49.8, name: "New to a brand", of: "of prescriptions for patients new to a brand" },
];

/** The page's one big moment: the capsule stays put while scrolling moves its join from one definition to the next. */
export function ThreeShares() {
  const { ref, beat, go } = useBeat<HTMLElement>(SHARES.length);
  const { share, of } = SHARES[beat];
  return (
    <section ref={ref} className="bg-stage text-stage-foreground motion-safe:h-[300vh]">
      <div className="flex flex-col justify-center gap-[clamp(20px,4.5vh,48px)] overflow-hidden py-16 motion-safe:sticky motion-safe:top-0 motion-safe:h-dvh motion-safe:py-6">
        <div className="mx-auto grid w-full max-w-[1240px] gap-x-16 gap-y-3 px-4 sm:px-8 md:grid-cols-2 md:items-end">
          <h2 className="type-title text-balance max-sm:text-[30px]">What is Glucavex’s market share?</h2>
          <p className="type-body text-stage-muted max-sm:text-[15px]">All three answers are correct for Q2 2026. They define “market share” differently, which is how sales, brand and market access end up arguing. Here you approve one, and every answer uses it.</p>
        </div>

        <div aria-hidden="true" className="relative mx-auto h-[clamp(110px,32vh,320px)] max-sm:h-[128px] w-[calc(100%-32px)] max-w-[1440px] sm:w-[calc(100%-64px)]">
          <div className="dots absolute inset-0 rounded-pill border border-stage-line" />
          <div className="absolute inset-0 overflow-hidden rounded-pill">
            <div className="h-full bg-coral transition-[width] duration-900 ease-join" style={{ width: `${share}%` }} />
            <div className="absolute inset-y-0 w-2.5 -translate-x-1/2 bg-stage transition-[left] duration-900 ease-join" style={{ left: `${share}%` }} />
          </div>
        </div>

        <div className="mx-auto grid w-full max-w-[1240px] items-end gap-x-16 gap-y-5 px-4 sm:px-8 md:grid-cols-2">
          <p aria-live="polite" className="grid gap-2">
            <span key={share} className="text-[clamp(72px,15vh,168px)] leading-[0.9] font-[650] tracking-[-0.045em] motion-safe:animate-rise">{share}%</span>
            <span className="type-lead">{of}</span>
          </p>
          <div role="group" aria-label="How market share is defined" className="grid grid-cols-3 gap-1.5">
            {SHARES.map(({ name }, i) => (
              <button key={name} type="button" aria-pressed={i === beat} onClick={() => go(i)}
                className={cn("type-ui min-h-12 rounded-md border border-stage-line px-2 py-2 transition-colors duration-300 focus-visible:outline-stage-foreground", i === beat ? "border-coral bg-coral font-semibold text-coral-foreground" : "hover:bg-stage-line")}>{name}</button>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
