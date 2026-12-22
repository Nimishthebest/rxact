import { useEffect, useRef, useState, type ReactNode } from "react";
import { suggest, type SuggestBox } from "@/lib/api";
import { cn } from "@/lib/utils";

const PAUSE_MS = 450;
const LAYOUT = "type-body col-start-1 row-start-1 w-full border px-3 py-2 whitespace-pre-wrap wrap-anywhere";

/** A text box that suggests how the sentence could go on, in grey, when the person pauses.
 *  Tab or the button takes it, Escape or typing on dismisses it. Without a suggestion, Tab moves on as usual. */
export function Autofill({ id, dataset, box, about = "", value, onChange, maxLength, placeholder, hint, rows = 3, autoFocus }: {
  id: string; dataset: string; box: SuggestBox; about?: string; value: string; onChange: (text: string) => void;
  maxLength: number; placeholder?: string; hint: ReactNode; rows?: number; autoFocus?: boolean;
}) {
  const [offer, setOffer] = useState({ after: "", text: "" });       // what to add, and the text it was made for
  const [asking, setAsking] = useState<string | null>(null);         // the text to ask about after the pause
  const field = useRef<HTMLTextAreaElement>(null);
  const accepting = useRef(false);

  // typing along with the suggestion keeps the rest of it
  const whole = offer.after + offer.text;
  const ghost = offer.text && value.length >= offer.after.length && whole.startsWith(value) ? whole.slice(value.length) : "";

  useEffect(() => {
    if (asking === null) return;
    const stop = new AbortController();
    const timer = setTimeout(() => {
      suggest(dataset, { box, about, text: asking }, stop.signal)
        .then(({ text }) => { if (!stop.signal.aborted) setOffer({ after: asking, text: text.slice(0, maxLength - asking.length) }); }, () => { /* typing works without it */ });
    }, PAUSE_MS);
    return () => { clearTimeout(timer); stop.abort(); };
  }, [asking, dataset, box, about, maxLength]);

  function type(text: string) {
    onChange(text);
    const atEnd = field.current!.selectionStart === text.length;
    const along = !!ghost && text.length > value.length && whole.startsWith(text) && text !== whole;
    setAsking(!accepting.current && atEnd && !along && text.trim().length >= 3 ? text : null);
    if (!along) setOffer({ after: "", text: "" });
  }
  function accept() {
    const el = field.current!;
    el.focus();
    el.setSelectionRange(value.length, value.length);
    accepting.current = true;
    // as if typed, so Ctrl+Z takes it back
    if (!document.execCommand("insertText", false, ghost)) type(value + ghost);
    accepting.current = false;
  }
  const dismiss = () => { setOffer({ after: "", text: "" }); setAsking(null); };

  return (
    <div className="grid gap-2">
      <div className="grid rounded-md bg-background">
        <div aria-hidden="true" className={cn(LAYOUT, "border-transparent")} style={{ minHeight: `calc(${rows}lh + 18px)` }}>
          <span className="invisible">{value}</span><span className="text-muted-foreground">{ghost}</span>{"\u200b"}
        </div>
        <textarea ref={field} id={id} rows={1} maxLength={maxLength} value={value} placeholder={placeholder} aria-describedby={`${id}-hint`} autoFocus={autoFocus}
          className={cn(LAYOUT, "h-full resize-none overflow-hidden rounded-md border-input bg-transparent placeholder:text-muted-foreground")}
          onChange={(e) => type(e.target.value)} onBlur={() => setAsking(null)}
          onKeyDown={(e) => {
            if (!ghost || e.nativeEvent.isComposing) return;
            if (e.key === "Tab" && !e.shiftKey && !e.ctrlKey && !e.altKey) { e.preventDefault(); accept(); }
            if (e.key === "Escape") { e.stopPropagation(); dismiss(); }
          }} />
      </div>
      <div className="flex min-h-9 items-center gap-3">
        <p id={`${id}-hint`} className="type-small text-muted-foreground">{hint}</p>
        {ghost && <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={accept}
          className="type-small ml-auto flex min-h-9 shrink-0 items-center gap-2 rounded-md px-2 font-semibold hover:bg-accent motion-safe:animate-rise">
          Use suggestion<kbd className="rounded-sm border bg-muted px-1.5 font-sans font-normal text-muted-foreground pointer-coarse:hidden">Tab</kbd></button>}
        <span role="status" className="sr-only">{ghost && `Suggestion: ${ghost}`}</span>
      </div>
    </div>
  );
}
