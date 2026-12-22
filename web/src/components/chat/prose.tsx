import { Fragment, type ReactNode } from "react";
import { cn } from "@/lib/utils";

// An answer's text: paragraphs, "- " lists and **bold**, nothing else. Always rendered as text, never as HTML.
const inline = (text: string, look: (s: string) => ReactNode = (s) => s) => text.split(/\*\*(.+?)\*\*/g).map((s, i) => (i % 2 ? <b key={i}>{look(s)}</b> : <Fragment key={i}>{look(s)}</Fragment>));

/** 12.5%, 1,948 or 3.2 stand out; years, quarters and counts of things don't. */
const figures = (text: string) => text.split(/(\d[\d,]*(?:\.\d+)?%|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+)/g).map((s, i) => (i % 2 ? <span key={i} className="text-primary">{s}</span> : s));

/** The first sentence is set larger; a long first paragraph continues below it at normal size. */
function splitLead(text: string) {
  const first = text.match(/^.+?[.?!](?:\*\*)?(?=\s+["“(*]*[A-Z0-9])/)?.[0];
  const whole = !first || first.split("**").length % 2 === 0;      // no second sentence, or a cut inside **bold**
  return whole ? [text] : [first, text.slice(first.length).trim()];
}

const LEAD = "text-[clamp(21px,2.1vw,28px)] leading-[1.24] font-[620] tracking-[-0.02em] text-pretty";

export function Prose({ text }: { text: string }) {
  const out: ReactNode[] = [];
  const paragraph = (s: string, className?: string) => out.push(<p key={out.length} className={cn("type-body wrap-anywhere", className)}>{inline(s, className === LEAD ? figures : undefined)}</p>);
  for (const block of text.split(/\n\s*\n/)) {
    let items: string[] = [], lines: string[] = [];
    const flush = () => {
      if (items.length) out.push(<ul key={out.length} className="type-body grid list-disc gap-1 pl-5">{items.map((s, i) => <li key={i}>{inline(s)}</li>)}</ul>);
      if (lines.length) {
        const joined = lines.join(" ");
        if (joined.startsWith("Note: ")) paragraph(joined.replace(/^Note: (.)/, (_, c: string) => c.toUpperCase()), "type-ui rounded-md bg-caution-soft px-4 py-3 text-caution");
        else if (out.length) paragraph(joined);
        else splitLead(joined).forEach((s, i) => paragraph(s, i ? undefined : LEAD));
      }
      items = []; lines = [];
    };
    for (const line of block.split("\n").map((l) => l.trim()).filter(Boolean)) {
      const item = line.match(/^[-*•]\s+(.*)/)?.[1];
      if (item ? lines.length : items.length) flush();
      if (item) items.push(item); else lines.push(line);
    }
    flush();
  }
  return out;
}
