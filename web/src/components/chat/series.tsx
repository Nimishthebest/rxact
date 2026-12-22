import { cn } from "@/lib/utils";

// The six series colours in their fixed order (index.css). Written out so Tailwind finds the class names.
export const FILL = ["fill-series-1", "fill-series-2", "fill-series-3", "fill-series-4", "fill-series-5", "fill-series-6"];
export const STROKE = ["stroke-series-1", "stroke-series-2", "stroke-series-3", "stroke-series-4", "stroke-series-5", "stroke-series-6"];
export const BG = ["bg-series-1", "bg-series-2", "bg-series-3", "bg-series-4", "bg-series-5", "bg-series-6"];

/** Which colour is which. stacked: one per line with its value, for a tooltip. */
export function Legend({ names, values, stacked }: { names: string[]; values?: string[]; stacked?: boolean }) {
  return (
    <ul className={cn("type-small", stacked ? "mt-1 grid gap-1" : "mb-3 flex flex-wrap gap-x-4 gap-y-1")}>
      {names.map((name, i) => (
        <li key={name} className="flex items-center gap-2"><i aria-hidden="true" className={cn("size-2.5 shrink-0 rounded-[3px]", BG[i])} />{name}
          {values && <b className="ml-auto pl-4 font-semibold">{values[i]}</b>}</li>
      ))}
    </ul>
  );
}
