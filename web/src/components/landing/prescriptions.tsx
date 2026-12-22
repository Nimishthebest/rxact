import { SHARES } from "@/components/landing/dots/figures";
import { useBeat } from "@/lib/motion";
import { cn } from "@/lib/utils";

const WAYS = [
  { name: "Whole market", of: "of every prescription in the market" },
  { name: "Its drug class", of: "of prescriptions in its own drug class" },
  { name: "New to a brand", of: "of prescriptions for patients new to a brand" },
];

/** Held while scrolling: the same prescriptions, counted three ways. Dots that a definition leaves out drift away. */
export function Prescriptions() {
  const { ref, beat, go } = useBeat<HTMLElement>(WAYS.length);
  const [ours, all] = SHARES[beat];
  return (
    <section ref={ref} className="bg-stage text-stage-foreground motion-safe:h-[320vh]">
      <div className="relative z-2 flex flex-col justify-center gap-[clamp(18px,4vh,44px)] py-16 motion-safe:sticky motion-safe:top-0 motion-safe:h-dvh motion-safe:py-6">
        <div className="mx-auto grid w-full max-w-[1240px] gap-x-16 gap-y-3 px-4 sm:px-8 md:grid-cols-2 md:items-end">
          <h2 className="text-[clamp(30px,4.4vw,60px)] leading-[1.02] font-[650] tracking-[-0.035em] text-balance">Which market share did you mean?</h2>
          <p className="type-body text-stage-muted max-sm:text-[15px]">Each dot is one prescription in the sample data, April to June 2026. Orange ones are Glucavex. All three answers below are correct, which is how teams end up arguing.</p>
        </div>

        <div data-figure={`share-${beat}`} data-ground="stage" aria-hidden="true" className="mx-auto h-[clamp(130px,36vh,380px)] max-sm:h-[150px] w-[calc(100%-32px)] max-w-[1440px] sm:w-[calc(100%-64px)]" />

        <div className="mx-auto grid w-full max-w-[1240px] items-end gap-x-16 gap-y-5 px-4 sm:px-8 md:grid-cols-2">
          <p aria-live="polite" className="grid gap-2">
            <span key={beat} className="text-[clamp(72px,15vh,168px)] leading-[0.9] font-[650] tracking-[-0.045em] motion-safe:animate-rise">{((100 * ours) / all).toFixed(1)}%</span>
            <span className="type-lead max-sm:text-[17px]">{WAYS[beat].of}</span>
            <span className="type-ui font-normal text-stage-muted">{ours.toLocaleString("en-US")} of {all.toLocaleString("en-US")}</span>
          </p>
          <div role="group" aria-label="How market share is defined" className="grid grid-cols-3 gap-1.5">
            {WAYS.map(({ name }, i) => (
              <button key={name} type="button" aria-pressed={i === beat} onClick={() => go(i)}
                className={cn("type-ui min-h-12 rounded-md border border-stage-line px-2 py-2 transition-colors duration-300 focus-visible:outline-stage-foreground", i === beat ? "border-coral bg-coral font-semibold text-coral-foreground" : "bg-stage hover:bg-stage-line")}>{name}</button>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
