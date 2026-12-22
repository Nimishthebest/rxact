import { useSeen } from "@/lib/motion";
import { cn } from "@/lib/utils";

/** A section heading whose words come up one after the other, once. "\n" starts a new line. */
export function Title({ children, className }: { children: string; className?: string }) {
  const [ref, seen] = useSeen<HTMLHeadingElement>();
  return (
    <h2 ref={ref} className={cn("words", seen && "in", className)}>
      {children.split(/( |\n)/).map((word, i) => (word === "\n" ? <br key={i} /> : word !== " " && <span key={i}><span style={{ transitionDelay: `${i * 28}ms` }}>{word}</span>{" "}</span>))}
    </h2>
  );
}
