import { useState } from "react";
import { Autofill } from "@/components/definitions/autofill";
import { Columns, count, DefinitionFile, useWork } from "@/components/definitions/parts";
import { Problem } from "@/components/problem";
import { Button } from "@/components/ui/button";
import type { Upload } from "@/lib/api";

const SUMMARY = "type-ui cursor-pointer py-3 font-semibold";

/** The files are in but there is no draft yet: it never started, or it failed. */
export function Files({ upload, onDraft, onApprove }: {
  upload: Upload; onDraft: (body: { notes: string }) => Promise<void>; onApprove: (body: { layer_yaml: string }) => Promise<void>;
}) {
  const [notes, setNotes] = useState("");
  const { working, problem, run } = useWork();
  const shown = problem || upload.error;
  return (
    <>
      <h1 className="type-title max-sm:text-[30px]">Now say what your numbers mean</h1>
      <p className="type-body">Your files are in: {count(upload.tables.length, "table")}, {count(upload.tables.reduce((n, t) => n + t.rows, 0), "row")}. AI writes a first draft of each metric and you correct it.</p>
      <div className="grid gap-2">
        <label htmlFor="notes" className="type-ui font-semibold">Anything the files don’t say?</label>
        <Autofill id="notes" dataset={upload.name} box="notes" maxLength={4000} value={notes} onChange={setNotes} placeholder="Our brand is … Only submitted calls count."
          hint="Which brand is yours helps the most. You can leave this empty." />
      </div>
      {shown && <Problem>{shown}</Problem>}
      <Button variant="primary" size="lg" className="justify-self-start" disabled={working} onClick={() => run(() => onDraft({ notes: notes.trim() }))}>Draft the definitions</Button>
      <p className="type-small text-muted-foreground">Drafting, and the suggestions while you type, send your text, column names, value ranges and common values to Claude. Whole rows are never sent at this step.</p>
      <section className="mt-6 grid gap-2">
        <h2 className="type-heading">What we found in your files</h2>
        <div className="divide-y">
          {upload.tables.map((t) => (
            <details key={t.name}>
              <summary className={SUMMARY}><span className="type-sql">{t.name}</span> <span className="font-normal text-muted-foreground">{count(t.rows, "row")}, from {t.source}</span></summary>
              <div className="grid gap-3 pb-4"><Columns table={t} /></div>
            </details>
          ))}
          {upload.joins.length > 0 && <details><summary className={SUMMARY}>How the tables connect</summary><ul className="type-ui grid gap-2 pb-4 font-normal wrap-anywhere">{upload.joins.map((j) => <li key={j}>{j}</li>)}</ul></details>}
          <details><summary className={SUMMARY}>I already have a semantic layer file</summary><div className="pb-4"><DefinitionFile text="" onApprove={onApprove} /></div></details>
        </div>
      </section>
    </>
  );
}
