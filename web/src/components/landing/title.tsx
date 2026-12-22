import { useSeen } from "@/lib/motion";
import { cn } from "@/lib/utils";

/** A section heading whose words come up one after the other, once. Screen readers get the plain sentence. */
export function Title({ children, className }: { children: string; className?: string }) {
  const [ref, seen] = useSeen<HTMLHeadingElement>();
  return (
    <h2 ref={ref} className={cn("words", seen && "in", className)}>
      {children.split(" ").map((word, i) => <span key={i}><span style={{ transitionDelay: `${i * 55}ms` }}>{word}</span>{" "}</span>)}
    </h2>
  );
}
