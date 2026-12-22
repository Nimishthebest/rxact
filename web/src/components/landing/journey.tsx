import { FRACTION_BOX, REGION_BOX, REGIONS } from "@/components/landing/dots/figures";
import { useBeat } from "@/lib/motion";
import { cn } from "@/lib/utils";

const STEPS = [
  { figure: "files", title: "Bring your files as they are", text: "Excel and CSV, with whatever column names they came with." },
  { figure: "fraction", title: "Approve what each number means", text: "Claude drafts the definitions. You correct them in plain words." },
  { figure: "regions", title: "Ask, and get the same answer every time", text: "Your definition becomes the SQL. No one has to remember it." },
];

/** Held while scrolling: one set of dots goes from spreadsheets to a definition to an answer. */
export function Journey() {
  const { ref, beat, go } = useBeat<HTMLElement>(STEPS.length);
  return (
    <section ref={ref} className="border-t bg-sidebar motion-safe:h-[330vh]">
      <div className="relative z-2 mx-auto grid w-full max-w-[1240px] content-center gap-x-14 gap-y-6 px-4 py-14 motion-safe:sticky motion-safe:top-0 motion-safe:h-dvh motion-safe:py-6 sm:px-8 lg:grid-cols-[5fr_8fr] lg:items-center">
        <div>
          <h2 className="sr-only">From your files to an answer</h2>
          <ol className="grid gap-1 lg:gap-5">
            {STEPS.map(({ title, text }, i) => (
              <li key={title}>
                <button type="button" aria-current={i === beat ? "step" : undefined} onClick={() => go(i)}
                  className={cn("block w-full rounded-md py-1.5 text-left transition-colors duration-500", i === beat ? "text-foreground" : "text-input hover:text-muted-foreground max-lg:sr-only max-lg:focus:not-sr-only")}>
                  <span className="block text-[clamp(28px,3vw,44px)] leading-[1.06] font-[650] tracking-[-0.03em] text-balance">{title}</span>
                  <span className={cn("grid transition-[grid-template-rows,opacity] duration-500 ease-join", i === beat ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0")}><span className="type-lead block overflow-hidden pt-0 text-muted-foreground"><span className="block pt-3">{text}</span></span></span>
                </button>
              </li>
            ))}
          </ol>
        </div>
        <div data-figure={STEPS[beat].figure} className="relative h-[clamp(300px,52vh,480px)] lg:h-[min(74vh,640px)]">
          <div key={beat} className="absolute inset-0 motion-safe:animate-label">{beat === 0 ? null : beat === 1 ? <Definition /> : <Answer />}</div>
        </div>
      </div>
    </section>
  );
}

function Definition() {
  const line = "absolute left-[1%] type-subheading";
  return (
    <>
      <p className={line} style={{ top: `${100 * FRACTION_BOX.top - 8}%` }}>Glucavex prescriptions</p>
      <p className={line} style={{ top: `${100 * FRACTION_BOX.bottom - 8}%` }}>All prescriptions</p>
      <p className="absolute top-[14%] right-[1%] w-[56%] text-[clamp(22px,2.6vw,36px)] leading-tight font-[650] tracking-[-0.025em] sm:top-[16%]">TRx market share<span className="type-body block font-normal tracking-normal text-muted-foreground max-[379px]:sr-only">Glucavex prescriptions divided by all prescriptions in the market</span></p>
      <p className="type-small absolute bottom-0 left-[1%] text-muted-foreground max-sm:hidden">One dot is one prescription, at the same scale in both.</p>
    </>
  );
}

const Answer = () => (
  <ul aria-label="Glucavex TRx market share by region, Q2 2026" className="absolute inset-0">
    {REGIONS.map(([name, ours, all], i) => (
      <li key={name} className="absolute inset-x-0 flex -translate-y-1/2 items-center justify-between" style={{ top: `${((i + 0.5) / REGIONS.length) * 100}%` }}>
        <span className="type-subheading max-xl:text-[14px] max-[379px]:text-[13px]" style={{ width: `${100 * REGION_BOX.left - 1}%` }}>{name}</span>
        <b className="text-right text-[clamp(16px,2.1vw,30px)] max-[379px]:text-[14px] tracking-[-0.02em]">{((100 * ours) / all).toFixed(1)}%</b>
      </li>
    ))}
  </ul>
);
