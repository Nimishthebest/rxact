import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, X } from "lucide-react";
import { count, DefinitionFile, useWork, withEdit, type Edits } from "@/components/definitions/parts";
import { Problem } from "@/components/problem";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { changeDefinitions, getDefinitions, title, type Definitions, type Metric, type MetricEdit } from "@/lib/api";
import { cn } from "@/lib/utils";

/** The definitions a dataset answers with, beside the chat. Changes apply from the next question. */
export function DefinitionsPanel({ name, open, onClose, onSaved }: { name: string; open: boolean; onClose: () => void; onSaved: () => void }) {
  const [now, setNow] = useState<Definitions | null>(null);
  const [failure, setFailure] = useState("");
  const [edits, setEdits] = useState<Edits>({});
  const [saved, setSaved] = useState(false);
  const box = useRef<HTMLElement>(null);
  const { working, problem, setProblem, run } = useWork();
  const changes = Object.keys(edits).length;

  const load = useCallback(async () => {
    setFailure("");
    try { setNow(await getDefinitions(name)); } catch (e) { setFailure((e as Error).message); }
  }, [name]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { if (open) box.current?.focus({ preventScroll: true }); }, [open]);
  useEffect(() => {
    if (!changes) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [changes]);

  async function apply(body: { metrics: MetricEdit[] } | { layer_yaml: string }) {
    setSaved(false);
    setNow(await changeDefinitions(name, body));
    setEdits({});
    setSaved(true);
    onSaved();
  }
  function save() {
    const changed = now!.metrics.filter((m) => m.name in edits).map(({ name, label, description }) => ({ name, label, description, keep: true, ...edits[name] }));
    if (changed.some((m) => m.keep && !m.label.trim())) return setProblem("Every metric needs a name.");
    void run(() => apply({ metrics: changed.map((m) => ({ ...m, label: m.label.trim() || m.name })) }));
  }
  const edit = (metric: Metric, change: Edits[string]) => { setProblem(""); setSaved(false); setEdits((all) => withEdit(all, metric, change)); };

  const groups = new Map<string, Metric[]>();                   // by the tables the numbers come from
  for (const m of now?.metrics ?? []) groups.set(m.tables.join(" and "), [...(groups.get(m.tables.join(" and ")) ?? []), m]);

  return (
    <aside ref={box} hidden={!open} tabIndex={-1} aria-label={`Definitions for ${title(name)}`} onKeyDown={(e) => { if (e.key === "Escape") onClose(); }}
      className="fixed inset-y-0 right-0 z-20 w-full not-[[hidden]]:flex flex-col border-l bg-background shadow-raised outline-none sm:w-[440px] xl:static xl:shrink-0 xl:shadow-none">
      <header className="flex h-16 shrink-0 items-center justify-between border-b pr-3 pl-5">
        <h2 className="type-subheading">Definitions</h2>
        <Button variant="ghost" size="icon" aria-label="Close definitions" onClick={onClose}><X /></Button>
      </header>
      <div className="grid min-h-0 flex-1 content-start gap-6 overflow-y-auto px-5 py-5">
        {failure ? <div className="grid justify-items-start gap-4"><Problem>{failure}</Problem><Button onClick={load}>Try again</Button></div>
          : !now ? <p role="status" className="type-ui text-muted-foreground">Reading the data. The first time takes a few seconds.</p>
          : (
            <>
              <p className="type-ui font-normal text-muted-foreground">{now.editable ? "Every answer is calculated from these. Changes apply from your next question."
                : "Every answer is calculated from these. They can’t be changed for a sample dataset, only for data you add."}</p>
              {[...groups].map(([table, metrics]) => (
                <section key={table} className="grid gap-1">
                  <h3 className="type-small text-muted-foreground wrap-anywhere">{table}</h3>
                  <ul className="divide-y border-y">{metrics.map((m) => <MetricRow key={m.name} metric={m} change={edits[m.name]} editable={now.editable && !working} edit={(c) => edit(m, c)} />)}</ul>
                </section>
              ))}
              <Fold label="Ways to split and filter" side={now.dimensions.length}>
                <ul className="divide-y">{now.dimensions.map((d) => (
                  <li key={d.label} className="type-ui grid gap-0.5 py-2.5"><b className="font-semibold">{d.label}</b><span className="font-normal text-muted-foreground wrap-anywhere">{d.values.join(", ") || d.description}</span></li>
                ))}</ul>
              </Fold>
              <Fold label="Full definition file">
                {!now.editable ? <Textarea readOnly aria-label="Definitions as YAML" rows={16} value={now.layer_yaml} className="type-sql" />
                  : changes ? <p className="type-ui font-normal text-muted-foreground">Save or discard your other changes first. This file replaces everything.</p>
                  : <div className="grid gap-4"><p className="type-ui font-normal text-muted-foreground">Add a metric or change a formula here.</p>
                      <DefinitionFile key={now.layer_yaml} text={now.layer_yaml} action="Check and save" onApprove={apply} /></div>}
              </Fold>
            </>
          )}
      </div>
      {(changes > 0 || saved || problem) && (
        <footer className="grid gap-3 border-t px-5 py-4">
          {problem && <Problem>{problem}</Problem>}
          {changes > 0 ? (
            <div className="flex flex-wrap items-center gap-3">
              <Button variant="primary" disabled={working} onClick={save}>{working ? "Checking it on your data" : `Save ${count(changes, "change")}`}</Button>
              <Button variant="ghost" disabled={working} onClick={() => { setEdits({}); setProblem(""); }}>Discard</Button>
            </div>
          ) : saved && <p role="status" className="type-ui rounded-md bg-approved-soft px-4 py-3 text-approved">Saved. Your next question uses these definitions. Earlier answers stay as they were.</p>}
        </footer>
      )}
    </aside>
  );
}

function Fold({ label, side, children }: { label: string; side?: React.ReactNode; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <section>
      <h3><button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="type-ui flex min-h-10 w-full items-center gap-2 text-left font-semibold">
        {label}<span className="type-small ml-auto text-muted-foreground">{side}</span><Chevron open={open} /></button></h3>
      <div hidden={!open} className="pt-2">{children}</div>
    </section>
  );
}

const Chevron = ({ open }: { open: boolean }) => <ChevronDown aria-hidden="true" className={cn("size-4 shrink-0 text-muted-foreground transition-transform", open && "rotate-180")} />;

function MetricRow({ metric: m, change, editable, edit }: { metric: Metric; change?: Edits[string]; editable: boolean; edit: (change: Edits[string]) => void }) {
  const [open, setOpen] = useState(false);
  const { label, description, keep } = { ...m, keep: true, ...change };
  const id = `definition-${m.name}`;
  return (
    <li>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="type-ui flex min-h-11 w-full items-center gap-3 py-2 text-left">
        <span className="min-w-0 flex-1 font-semibold wrap-anywhere">{keep ? label || "No name" : <s className="font-normal text-muted-foreground">{label}</s>}</span>
        {change && <span className="type-small text-berry dark:text-primary">{keep ? "Edited" : "Removed"}</span>}
        <span className="type-small text-muted-foreground">{m.total}</span><Chevron open={open} />
      </button>
      {open && (
        <div className="grid gap-4 pt-1 pb-5">
          {keep && editable && <label className="type-small grid gap-1.5" htmlFor={`${id}-name`}>Name<Input id={`${id}-name`} value={label} maxLength={80} autoComplete="off" aria-invalid={!label.trim()} onChange={(e) => edit({ label: e.target.value })} /></label>}
          {keep && (editable ? <label className="type-small grid gap-1.5" htmlFor={`${id}-meaning`}>What it means<Textarea id={`${id}-meaning`} rows={3} maxLength={600} value={description} placeholder="What does this mean to your team?" onChange={(e) => edit({ description: e.target.value })} /></label>
            : description && <p className="type-ui font-normal">{description}</p>)}
          <p className="type-ui rounded-md bg-muted px-3 py-2 font-normal wrap-anywhere">{m.formula}</p>
          {editable && <Button className="justify-self-start" onClick={() => edit({ keep: !keep })}>{keep ? "Remove this metric" : "Put it back"}</Button>}
        </div>
      )}
    </li>
  );
}
