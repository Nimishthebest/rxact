import { useEffect, useMemo, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { ArrowLeft, ArrowRight, Search } from "lucide-react";
import { Caution, Columns, count, DefinitionFile, useWork } from "@/components/definitions/parts";
import { Mark } from "@/components/mark";
import { Problem } from "@/components/problem";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { title, type Metric, type MetricEdit, type Question, type Review, type Table, type Upload } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Only what the person changed, by metric name; everything else stays as drafted. */
export type Edits = Record<string, Partial<Omit<MetricEdit, "name">>>;
/** Only the answers they changed, by question. */
export type Answers = Record<string, string>;

type Selected = { kind: "metric" | "table"; name: string } | { kind: "questions" | "splits" | "notes" | "file" };
type EditedMetric = Metric & { keep: boolean; edited: boolean; tables: string[]; parts: (string | { name: string })[] };

/** Apply the edits, and read from each formula which tables and metrics it uses ("Sum of trx in rx_weekly", "A divided by B"). */
function editedMetrics(metrics: Metric[], tables: Table[], edits: Edits): EditedMetric[] {
  const names = new Set(tables.map((t) => t.name));
  const tableOf = (m: Metric) => [...m.formula.matchAll(/ in (\w+)(?=, only where |$)/g)].map((x) => x[1]).find((t) => names.has(t));
  const byLabel = new Map(metrics.map((m) => [m.label, m]));
  const labels = [...byLabel.keys()].filter(Boolean).sort((a, b) => b.length - a.length).map((l) => l.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const anyLabel = new RegExp(`(?<!\\w)(${labels.join("|")})(?!\\w)`);

  const partsOf = (m: Metric) => (tableOf(m) || !labels.length ? [m.formula]
    : m.formula.split(anyLabel).filter(Boolean).map((s) => { const used = byLabel.get(s); return used && used !== m ? { name: used.name } : s; }));
  const byName = new Map(metrics.map((m) => [m.name, m]));
  const tablesOf = (m: Metric, depth = 0): string[] => {
    const own = tableOf(m);
    if (own || depth > 5) return own ? [own] : [];
    return [...new Set(partsOf(m).flatMap((p) => (typeof p === "string" ? [] : tablesOf(byName.get(p.name)!, depth + 1))))];
  };
  return metrics.map((m) => ({ ...m, keep: true, ...edits[m.name], edited: m.name in edits, tables: tablesOf(m), parts: partsOf(m) }));
}

export function ReviewScreen({ upload, review, edits, setEdits, answers, setAnswers, onDraft, onApprove }: {
  upload: Upload; review: Review;
  edits: Edits; setEdits: Dispatch<SetStateAction<Edits>>; answers: Answers; setAnswers: Dispatch<SetStateAction<Answers>>;
  onDraft: (body: { answers: Question[] }) => Promise<void>;
  onApprove: (body: { metrics: MetricEdit[] } | { layer_yaml: string }) => Promise<void>;
}) {
  const metrics = useMemo(() => editedMetrics(review.metrics, upload.tables, edits), [review.metrics, upload.tables, edits]);
  const [selected, setSelected] = useState<Selected>(review.questions.length || !metrics.length ? { kind: review.questions.length ? "questions" : "notes" } : { kind: "metric", name: metrics[0].name });
  const [open, setOpen] = useState(false);              // phones show the list or one definition, not both
  const panel = useRef<HTMLElement>(null);
  const { working, problem, setProblem, run } = useWork();
  const changedAnswers = review.questions.some((q) => q.question in answers);

  const select = (next: Selected) => { setSelected(next); setOpen(true); setProblem(""); };
  useEffect(() => { panel.current?.scrollTo(0, 0); if (open) panel.current?.focus({ preventScroll: true }); }, [selected, open]);

  function edit(name: string, change: Edits[string]) {
    setProblem("");
    const drafted = review.metrics.find((m) => m.name === name)!;
    setEdits((all) => {
      const next = { ...all[name], ...change };
      if (next.label === drafted.label) delete next.label;            // typed back to what it was
      if (next.description === drafted.description) delete next.description;
      if (next.keep) delete next.keep;
      const { [name]: _, ...others } = all;
      return Object.keys(next).length ? { ...others, [name]: next } : others;
    });
  }

  function approveAll() {
    if (changedAnswers) {
      select({ kind: "questions" });
      return setProblem("You changed an answer that isn’t in the definitions yet. Update the definitions with your answers first, or change it back.");
    }
    const unnamed = metrics.find((m) => m.keep && !m.label.trim());
    if (unnamed) {
      select({ kind: "metric", name: unnamed.name });
      return setProblem("Every metric needs a name.");
    }
    void run(() => onApprove({ metrics: metrics.filter((m) => m.edited).map((m) => ({ name: m.name, label: m.label.trim() || m.name, description: m.description, keep: m.keep })) }));
  }

  const metric = selected.kind === "metric" ? metrics.find((m) => m.name === selected.name) : undefined;
  const table = selected.kind === "table" ? upload.tables.find((t) => t.name === selected.name) : undefined;

  return (
    <div className="flex h-dvh flex-col">
      <header className="flex h-16 shrink-0 items-center gap-3 border-b px-4">
        <a href="/" aria-label="Pharma Semantic SQL, home" className="type-ui flex items-center gap-2 font-semibold whitespace-nowrap"><Mark /><span className="max-md:hidden">Pharma Semantic SQL</span></a>
        <p className="type-ui min-w-0 truncate text-muted-foreground">{title(upload.name)}</p>
        <div className="ml-auto flex shrink-0 items-center gap-2">
          <ThemeToggle />
          <Button variant="primary" disabled={working} onClick={approveAll}>
            {working ? <span role="status">Checking</span> : <>Approve<span className="-ml-1 max-sm:hidden">and open the chat</span></>}<ArrowRight aria-hidden="true" />
          </Button>
        </div>
      </header>
      {problem && <div className="border-b p-3"><Problem>{problem}</Problem></div>}
      <div className="flex min-h-0 flex-1">
        <Sidebar className={cn("md:flex", open && "max-md:hidden")} {...{ metrics, review, selected, select }} tables={upload.tables} />
        <main ref={panel} tabIndex={-1} className={cn("min-w-0 flex-1 overflow-y-auto px-4 py-6 outline-none sm:px-8 md:py-10", !open && "max-md:hidden")}>
          <Button variant="ghost" className="mb-4 -ml-3 md:hidden" onClick={() => setOpen(false)}><ArrowLeft aria-hidden="true" />All definitions</Button>
          <div className="mx-auto grid max-w-[720px] gap-8">
            {metric && <MetricPanel key={metric.name} metric={metric} all={metrics} problems={review.problems} edit={(c) => edit(metric.name, c)} select={select} />}
            {table && <TablePanel table={table} joins={upload.joins} metrics={metrics.filter((m) => m.tables.includes(table.name))} select={select} />}
            {selected.kind === "questions" && <Questions questions={review.questions} error={upload.error} {...{ answers, setAnswers, onDraft }} />}
            {selected.kind === "splits" && (
              <Panel heading="Ways to split and filter" text="People can ask for any metric by these, such as “by region” or “only commercial plans”.">
                <ul className="divide-y">{review.dimensions.map((d) => (
                  <li key={d.label} className="grid gap-x-4 py-3 sm:grid-cols-2"><b className="type-ui font-semibold">{d.label}</b><span className="type-ui font-normal text-muted-foreground wrap-anywhere">{d.values.join(", ") || d.description}</span></li>
                ))}</ul>
              </Panel>
            )}
            {selected.kind === "notes" && (
              <Panel heading="Notes on the draft" text="What the draft couldn’t do, and what it left out on purpose.">
                <Notes heading="Doesn’t run on your data yet" items={review.problems} />
                <Notes heading="Worth knowing" items={review.warnings} />
                <Notes heading="Left out" items={review.left_out} />
              </Panel>
            )}
            {selected.kind === "file" && (
              <Panel heading="Full definition file" text="For changes the forms don’t cover, such as a formula. Approving from here uses this file instead of your other edits.">
                <DefinitionFile text={review.layer_yaml} onApprove={onApprove} />
              </Panel>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}

// ---- the sidebar -------------------------------------------------------------------------------

function Sidebar({ className, metrics, tables, review, selected, select }: {
  className?: string; metrics: EditedMetric[]; tables: Table[]; review: Review; selected: Selected; select: (s: Selected) => void;
}) {
  const [tab, setTab] = useState<"metrics" | "tables">("metrics");
  const [find, setFind] = useState("");
  const hit = (text: string) => text.toLowerCase().includes(find.trim().toLowerCase());
  const row = (key: string, to: Selected, label: React.ReactNode, side?: React.ReactNode) => {
    const current = selected.kind === to.kind && (!("name" in to) || ("name" in selected && selected.name === to.name));
    return (
      <li key={key}>
        <button type="button" aria-current={current || undefined} onClick={() => select(to)}
          className={cn("type-ui flex min-h-10 w-full items-center justify-between gap-3 rounded-md px-3 py-2 text-left transition-colors hover:bg-accent", current && "bg-accent font-semibold text-accent-foreground")}>
          <span className="min-w-0 wrap-anywhere">{label}</span><span className="type-small shrink-0 text-muted-foreground">{side}</span>
        </button>
      </li>
    );
  };
  const flag = (text: string) => <span className="rounded-pill bg-caution-soft px-2 py-0.5 font-semibold text-caution">{text}</span>;
  const metricRow = (m: EditedMetric) => row(m.name, { kind: "metric", name: m.name },
    m.keep ? m.label || "No name" : <s className="text-muted-foreground">{m.label}</s>,
    !m.keep ? "Removed" : m.total === null ? flag("Doesn’t run") : <>{m.edited && <span className="mr-2 text-berry dark:text-primary">Edited</span>}{m.total}</>);
  const metricRows = metrics.filter((m) => hit(m.label)).map(metricRow);
  const tableRows = tables.filter((t) => hit([t.name, ...t.columns.map((c) => c.name)].join(" ")))
    .map((t) => row(t.name, { kind: "table", name: t.name }, <span className="type-sql">{t.name}</span>, count(t.rows, "row")));

  return (
    <nav aria-label="Definitions" className={cn("w-full shrink-0 flex-col bg-sidebar max-md:flex md:w-[320px] md:border-r", className)}>
      <div className="grid gap-3 p-4 pb-2">
        {review.questions.length > 0 && <ul>{row("questions", { kind: "questions" }, "Questions for you", flag(String(review.questions.length)))}</ul>}
        <div role="group" aria-label="Show" className="grid grid-cols-2 rounded-md bg-muted p-1">
          {(["metrics", "tables"] as const).map((t) => (
            <button key={t} type="button" aria-pressed={tab === t} onClick={() => { setTab(t); setFind(""); }}
              className={cn("type-ui min-h-8 rounded-sm text-muted-foreground", tab === t && "bg-background font-semibold text-foreground shadow-sm")}>{t === "metrics" ? "Metrics" : "Tables"}</button>
          ))}
        </div>
        <div className="relative">
          <Search className="absolute top-3 left-3 size-4 text-muted-foreground" aria-hidden="true" />
          <Input aria-label={tab === "metrics" ? "Find a metric" : "Find a table or column"} placeholder={tab === "metrics" ? "Find a metric" : "Find a table or column"} value={find} onChange={(e) => setFind(e.target.value)} className="pl-9" />
        </div>
      </div>
      <ul className="min-h-0 flex-1 overflow-y-auto px-4 py-1">
        {tab === "metrics" ? metricRows : tableRows}
        {!(tab === "metrics" ? metricRows : tableRows).length && <li className="type-small px-3 py-2 text-muted-foreground">Nothing called “{find}”.</li>}
      </ul>
      <ul className="border-t px-4 py-2">
        {row("splits", { kind: "splits" }, "Ways to split and filter", review.dimensions.length)}
        {review.problems.length + review.warnings.length + review.left_out.length > 0 && row("notes", { kind: "notes" }, "Notes on the draft", review.problems.length ? flag(String(review.problems.length)) : undefined)}
        {row("file", { kind: "file" }, "Full definition file")}
      </ul>
    </nav>
  );
}

// ---- what is open beside it --------------------------------------------------------------------

const Panel = ({ heading, text, children }: { heading: string; text: string; children: React.ReactNode }) => (
  <><div className="grid gap-2"><h1 className="type-title max-sm:text-[30px]">{heading}</h1><p className="type-body text-muted-foreground">{text}</p></div>{children}</>
);

const Notes = ({ heading, items }: { heading: string; items: string[] }) => items.length > 0 && (
  <section className="grid gap-3"><h2 className="type-subheading">{heading}</h2><ul className="type-body grid list-disc gap-2 pl-5 wrap-anywhere">{items.map((x) => <li key={x}>{x}</li>)}</ul></section>
);

const LINK = "font-semibold underline decoration-input underline-offset-4 hover:decoration-current";

function MetricPanel({ metric: m, all, problems, edit, select }: {
  metric: EditedMetric; all: EditedMetric[]; problems: string[]; edit: (change: Edits[string]) => void; select: (s: Selected) => void;
}) {
  const label = (name: string) => all.find((x) => x.name === name)?.label || name;
  if (!m.keep) {
    return (
      <Panel heading={m.label || m.name} text="You removed this metric. Nobody will be able to ask about it.">
        <Button className="justify-self-start" onClick={() => edit({ keep: true })}>Put it back</Button>
      </Panel>
    );
  }
  const about = problems.filter((p) => new RegExp(`\\b${m.name}\\b`).test(p));
  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
        <div className="grid min-w-[240px] flex-1 gap-2">
          <label htmlFor="label" className="type-ui font-semibold">Name</label>
          <Input id="label" value={m.label} maxLength={80} autoComplete="off" aria-invalid={!m.label.trim()} className="type-heading h-14 font-semibold" onChange={(e) => edit({ label: e.target.value })} />
        </div>
        {m.total !== null && <p className="grid gap-1"><span className="type-figure">{m.total}</span><span className="type-small text-muted-foreground">over all your data</span></p>}
      </div>
      {m.total === null && <Caution>{["This doesn’t run on your data yet. Remove it, or fix it in the full definition file.", ...about].join("\n")}</Caution>}
      <div className="grid gap-2">
        <label htmlFor="meaning" className="type-ui font-semibold">What it means</label>
        <Textarea id="meaning" rows={4} maxLength={600} value={m.description} placeholder="What does this mean to your team?" aria-describedby="meaning-hint" className="type-body" onChange={(e) => edit({ description: e.target.value })} />
        <p id="meaning-hint" className="type-small text-muted-foreground">The AI reads this to decide when a question is about this metric.</p>
      </div>
      <div className="grid gap-2">
        <h2 className="type-ui font-semibold">How it is calculated</h2>
        <p className="type-body rounded-md bg-muted px-4 py-3 wrap-anywhere">
          {m.parts.map((p, i) => (typeof p === "string" ? p : <button key={i} type="button" className={LINK} onClick={() => select({ kind: "metric", name: p.name })}>{label(p.name)}</button>))}
        </p>
        {m.tables.length > 0 && <p className="type-small text-muted-foreground">Uses {m.tables.map((t, i) => <span key={t}>{i > 0 && " and "}<button type="button" className={LINK} onClick={() => select({ kind: "table", name: t })}>{t}</button></span>)}</p>}
      </div>
      <Button className="justify-self-start" onClick={() => edit({ keep: false })}>Remove this metric</Button>
    </>
  );
}

function TablePanel({ table: t, metrics, joins, select }: { table: Table; metrics: EditedMetric[]; joins: string[]; select: (s: Selected) => void }) {
  const links = joins.filter((j) => j.split(" matches ").some((side) => side.startsWith(`${t.name}.`)));
  return (
    <Panel heading={t.name} text={`${count(t.rows, "row")}, from ${t.source}`}>
      <section className="grid gap-3">
        <h2 className="type-subheading">Metrics from this table</h2>
        {metrics.length ? <ul className="flex flex-wrap gap-2">{metrics.map((m) => <li key={m.name}><Button onClick={() => select({ kind: "metric", name: m.name })}>{m.label || "No name"}</Button></li>)}</ul>
          : <p className="type-body text-muted-foreground">None. It may still be used to split or filter.</p>}
      </section>
      <section className="grid gap-3"><h2 className="type-subheading">Columns</h2><Columns table={t} /></section>
      <Notes heading="Links to other tables" items={links} />
    </Panel>
  );
}

function Questions({ questions, answers, setAnswers, error, onDraft }: {
  questions: Question[]; answers: Answers; setAnswers: Dispatch<SetStateAction<Answers>>; error: string | null;
  onDraft: (body: { answers: Question[] }) => Promise<void>;
}) {
  const { working, problem, run } = useWork();
  const shown = problem || error;
  const answer = (q: Question, text: string) => setAnswers(({ [q.question]: _, ...others }) => (text === q.assumed ? others : { ...others, [q.question]: text }));
  return (
    <Panel heading={`${count(questions.length, "question")} only you can answer`} text="Each box shows what the draft assumes. Leave it if that’s right.">
      {questions.map((q, i) => (
        <div key={q.question} className="grid gap-2">
          <label htmlFor={`q${i}`} className="type-subheading">{q.question}</label>
          <Textarea id={`q${i}`} rows={3} className="type-body" value={answers[q.question] ?? q.assumed} onChange={(e) => answer(q, e.target.value)} />
        </div>
      ))}
      {shown && <Problem>{shown}</Problem>}
      <div className="grid justify-items-start gap-2">
        <Button variant="outline" disabled={working || !questions.some((q) => q.question in answers)}
          onClick={() => run(() => onDraft({ answers: questions.map((q) => ({ ...q, assumed: (answers[q.question] ?? q.assumed).trim() })) }))}>Update the definitions with my answers</Button>
        <p className="type-small text-muted-foreground">Claude rewrites the draft, which takes a minute or two. Names and meanings you edited are kept.</p>
      </div>
    </Panel>
  );
}
