import { useState, type ReactNode } from "react";
import { Problem } from "@/components/problem";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/input";
import type { Table } from "@/lib/api";

const ROLES: Record<string, string> = { id: "ID", time: "Date", measure: "Number", dimension: "Text" };

export const count = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

export const Caution = ({ children }: { children: ReactNode }) =>
  <div className="type-ui rounded-md bg-caution-soft px-4 py-3 whitespace-pre-line text-caution wrap-anywhere">{children}</div>;

/** Runs `work` once at a time and keeps its error message to show. */
export function useWork() {
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState("");
  async function run(work: () => Promise<void>) {
    if (working) return;
    setWorking(true);
    setProblem("");
    try { await work(); } catch (e) { setProblem((e as Error).message); }
    setWorking(false);
  }
  return { working, problem, setProblem, run };
}

export function Columns({ table }: { table: Table }) {
  return (
    <>
      {table.notes.map((n) => <Caution key={n}>{n}</Caution>)}
      <ul className="divide-y">
        {table.columns.map((c) => (
          <li key={c.name} className="grid gap-x-4 py-2.5 sm:grid-cols-2">
            <span className="type-sql wrap-anywhere">{c.name}</span>
            <span className="type-ui font-normal text-muted-foreground wrap-anywhere">{c.examples.join(", ") || ROLES[c.role]}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

/** The semantic layer as YAML, for what the forms can't change. */
export function DefinitionFile({ text, onApprove }: { text: string; onApprove: (body: { layer_yaml: string }) => Promise<void> }) {
  const [yaml, setYaml] = useState(text);
  const { working, problem, run } = useWork();
  return (
    <div className="grid gap-4">
      <label className="type-ui grid gap-2 font-semibold">Open a file
        <input type="file" accept=".yaml,.yml" className="font-normal file:mr-3 file:h-10 file:cursor-pointer file:rounded-md file:border file:border-input file:bg-background file:px-4 file:font-semibold"
          onChange={async (e) => { const file = e.target.files?.[0]; if (file) setYaml(await file.text()); }} />
      </label>
      <Textarea aria-label="Definitions as YAML" spellCheck={false} rows={20} value={yaml} onChange={(e) => setYaml(e.target.value)} className="type-sql" />
      {problem && <Problem>{problem}</Problem>}
      <Button className="justify-self-start" disabled={working || !yaml.trim()} onClick={() => run(() => onApprove({ layer_yaml: yaml }))}>
        {working ? "Checking it on your data" : "Check it and open the chat"}
      </Button>
    </div>
  );
}
