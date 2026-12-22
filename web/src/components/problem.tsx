import { useEffect, useRef } from "react";
import { TriangleAlert } from "lucide-react";

/** Something went wrong and the person can act on it. */
export function Problem({ children }: { children: string }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { box.current?.scrollIntoView({ block: "nearest" }); }, [children]);      // never fail off screen
  return (
    <div ref={box} role="alert" className="type-ui flex gap-3 rounded-md bg-destructive-soft px-4 py-3 whitespace-pre-line text-destructive">
      <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" /><p className="min-w-0 wrap-anywhere">{children}</p>
    </div>
  );
}
