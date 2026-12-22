import { useSeen } from "@/lib/motion";
import { cn } from "@/lib/utils";

/** Left half: how it goes today. Right half: what this does about it. */
const HALVES = [
  [["Every team has its own market share", "Sales, brand and finance bring three numbers to one meeting."], ["One definition, approved once", "Everyone’s answer comes from the same one."]],
  [["Small questions wait for an analyst", "A simple “by region?” turns into a request in a queue."], ["Ask it in plain English", "Get the answer in a sentence, with a chart and the table."]],
  [["You can’t tell where a number came from", "So someone rebuilds it in Excel to be sure."], ["Every answer shows its working", "The definition, the dates and the SQL, one click away."]],
  [["AI sounds just as sure when it’s wrong", "A confident guess looks like a fact."], ["Guesses are labelled", "You see when AI wrote the SQL instead of your approved metrics."]],
];

export function Halves() {
  return (
    <>
      <div aria-hidden="true" className="type-subheading mt-12 grid grid-cols-2 gap-1.5 text-muted-foreground max-md:hidden"><p className="pl-10">Today</p><p className="pl-10">With this</p></div>
      <ul className="mt-4 grid gap-4 max-md:mt-10">{HALVES.map((pair) => <Row key={pair[0][0]} pair={pair} />)}</ul>
    </>
  );
}

/** The two halves meet in the middle as the row arrives. */
function Row({ pair: [[problem, why], [answer, how]] }: { pair: string[][] }) {
  const [ref, seen] = useSeen<HTMLLIElement>();
  return (
    <li ref={ref} className={cn("join grid gap-1.5 md:grid-cols-2", seen && "in")}>
      <div className="grid content-center gap-1 border bg-background px-6 py-6 max-md:rounded-t-[28px] md:rounded-l-[64px] md:px-10 md:py-7"><h3 className="type-subheading"><span className="type-small block text-muted-foreground md:sr-only">Today</span>{problem}</h3><p className="type-body text-muted-foreground">{why}</p></div>
      <div className="grid content-center gap-1 bg-coral px-6 py-6 text-coral-foreground max-md:rounded-b-[28px] md:rounded-r-[64px] md:px-10 md:py-7"><h3 className="type-subheading"><span className="type-small block md:sr-only">With this</span>{answer}</h3><p className="type-body">{how}</p></div>
    </li>
  );
}
