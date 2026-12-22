import { useSeen } from "@/lib/motion";
import { cn } from "@/lib/utils";

/** What people put up with today, and what replaces it. */
const PAIRS = [
  ["Every team has its own market share", "One definition, approved once"],
  ["Small questions wait for an analyst", "You ask in plain English"],
  ["Nobody knows where a number came from", "Every answer shows its SQL"],
  ["AI sounds sure even when it’s wrong", "Guesses are labelled as guesses"],
];

export function Settled() {
  return <ul className="mt-12 grid gap-[clamp(36px,5vw,64px)] md:mt-20">{PAIRS.map((pair) => <Pair key={pair[0]} pair={pair} />)}</ul>;
}

/** The old line is struck out as it comes up the screen, then the new one arrives. */
function Pair({ pair: [before, after] }: { pair: string[] }) {
  const [ref, seen] = useSeen<HTMLLIElement>("-28%");
  return (
    <li ref={ref} className={cn("settle grid gap-x-12 gap-y-2 md:grid-cols-[2fr_3fr] md:items-baseline", seen && "in")}>
      <p className="type-lead text-muted-foreground"><s className="strike">{before}</s></p>
      <p className="text-[clamp(28px,4.2vw,58px)] leading-[1.04] font-[650] tracking-[-0.035em] text-balance">{after}</p>
    </li>
  );
}
