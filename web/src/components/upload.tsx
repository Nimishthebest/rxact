import { useEffect, useRef, useState, type DragEvent, type FormEvent } from "react";
import { ArrowRight, FileSpreadsheet, TriangleAlert, Upload as UploadIcon, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { chatUrl, definitionsUrl, getDatasets, startDraft, uploadFiles, type Dataset } from "@/lib/api";
import { cn } from "@/lib/utils";

const TYPES = /\.(xlsx|xlsm|csv)$/i;

function Problem({ children }: { children: string }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => box.current?.scrollIntoView({ block: "nearest" }), [children]);      // never fail off screen
  return (
    <div ref={box} role="alert" className="type-ui flex gap-3 rounded-md bg-destructive-soft px-4 py-3 whitespace-pre-line text-destructive">
      <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" /><p className="min-w-0 wrap-anywhere">{children}</p>
    </div>
  );
}

/** Choose files, name them, then upload and start the draft. The definitions page takes over from there. */
export function Upload() {
  const [files, setFiles] = useState<File[]>([]);
  const [name, setName] = useState("");
  const [notes, setNotes] = useState("");
  const [over, setOver] = useState(false);
  const [wrongFiles, setWrongFiles] = useState("");
  const [problem, setProblem] = useState("");
  const [working, setWorking] = useState("");
  const [uploaded, setUploaded] = useState("");     // set when the files are in but the draft didn't start: a retry skips the upload

  // The browser's Back button can bring this page back exactly as it was left, mid-upload.
  useEffect(() => {
    const reset = (e: PageTransitionEvent) => { if (e.persisted) location.reload(); };
    addEventListener("pageshow", reset);
    return () => removeEventListener("pageshow", reset);
  }, []);

  function choose(next: File[]) { setFiles(next); setUploaded(""); }

  function add(list: FileList) {
    const picked = [...list], good = picked.filter((f) => TYPES.test(f.name)), bad = picked.filter((f) => !TYPES.test(f.name));
    setWrongFiles(bad.length ? `Can’t read ${bad.map((f) => f.name).join(", ")}. Use .xlsx, .xlsm or .csv files.` : "");
    if (!good.length) return;
    choose([...files.filter((f) => !good.some((g) => g.name === f.name)), ...good]);
    if (!name) setName(good[0].name.replace(TYPES, "").replace(/[_-]+/g, " ").slice(0, 80));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (working) return;
    setProblem("");
    setWrongFiles("");
    try {
      let dataset = uploaded;
      if (!dataset) {
        setWorking("Reading your files");
        dataset = (await uploadFiles(name.trim(), files)).name;
        setUploaded(dataset);
      }
      setWorking("Starting the draft");
      await startDraft(dataset, notes.trim());
      location.href = definitionsUrl(dataset);
    } catch (error) {
      setProblem((error as Error).message);
      setWorking("");
    }
  }

  const drag = (on: boolean) => (e: DragEvent) => { e.preventDefault(); setOver(on); };
  const chosen = files.length > 0;

  return (
    <div className="grid gap-3">
      <label
        onDragOver={drag(true)} onDragLeave={drag(false)}
        onDrop={(e) => { drag(false)(e); if (!working) add(e.dataTransfer.files); }}
        className={cn("relative flex flex-wrap items-center gap-x-6 gap-y-3 rounded-lg border-[1.5px] border-dashed border-input bg-card p-6 transition-colors focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-ring sm:flex-nowrap",
          chosen ? "sm:p-4" : "sm:p-8", working ? "opacity-50" : "cursor-pointer hover:border-primary hover:bg-accent", over && "border-primary bg-accent")}>
        <input type="file" multiple accept=".xlsx,.xlsm,.csv" disabled={!!working} className="absolute inset-0 size-full cursor-[inherit] opacity-0"
          onChange={(e) => { if (e.target.files) add(e.target.files); e.target.value = ""; }} />
        <Button asChild variant="primary" size="lg"><span><UploadIcon aria-hidden="true" />{chosen ? "Add more files" : "Choose files"}</span></Button>
        <span className="grid gap-0.5">
          <b className="type-ui font-semibold">or drop them here</b>
          <span className="type-small text-muted-foreground">Excel or CSV, column names in the first row. Up to 20 files, 100 MB together.</span>
        </span>
      </label>
      {wrongFiles && <Problem>{wrongFiles}</Problem>}

      {chosen && (
        <ul className="type-ui">
          {files.map((file) => (
            <li key={file.name} className="flex min-h-11 items-center gap-3 border-b">
              <FileSpreadsheet className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
              <span className="min-w-0 flex-1 wrap-anywhere">{file.name}</span>
              <Button variant="ghost" size="icon" disabled={!!working} aria-label={`Remove ${file.name}`} onClick={() => choose(files.filter((f) => f !== file))}><X /></Button>
            </li>
          ))}
        </ul>
      )}

      {chosen && (
        <form onSubmit={submit} className="mt-2 grid gap-4">
          <div className="grid gap-2">
            <label htmlFor="name" className="type-ui font-semibold">What should we call this data?</label>
            <Input id="name" value={name} maxLength={80} autoComplete="off" disabled={!!working} onChange={(e) => { setName(e.target.value); setUploaded(""); }} />
          </div>
          <div className="grid gap-2">
            <label htmlFor="notes" className="type-ui font-semibold">Anything the files don’t say?</label>
            <Textarea id="notes" rows={2} value={notes} maxLength={4000} disabled={!!working} aria-describedby="notes-hint"
              placeholder="Our brand is … Only submitted calls count." onChange={(e) => setNotes(e.target.value)} />
            <p id="notes-hint" className="type-small text-muted-foreground">Which brand is yours helps the most. You can leave this empty.</p>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <Button type="submit" variant="primary" size="lg" disabled={!!working}>
              {uploaded && !working ? "Try the draft again" : "Upload and draft definitions"}<ArrowRight aria-hidden="true" />
            </Button>
            <p role="status" className="type-ui flex items-center gap-3 text-muted-foreground">{working && <><span className="loading-pill" />{working}</>}</p>
          </div>
        </form>
      )}

      {problem && <Problem>{problem}</Problem>}
      <p className="type-small mt-2 text-muted-foreground">Files stay on this computer. Column names, common values and results are sent to Claude, so don’t upload anything that identifies a patient.</p>
      {!chosen && <Samples />}
    </div>
  );
}

const SAMPLE_NOTES: Record<string, string> = {
  diabetes: "Weekly data for the brand Glucavex",
  immunology: "Monthly data for the brand Dermavio",
};

function Samples() {
  const [samples, setSamples] = useState<Dataset[]>([]);
  const [problem, setProblem] = useState("");
  useEffect(() => { getDatasets().then((all) => setSamples(all.filter((d) => !d.uploaded)), (e: Error) => setProblem(e.message)); }, []);

  if (problem) return <Problem>{problem}</Problem>;
  if (!samples.length) return null;
  return (
    <div className="mt-3 grid gap-3">
      <h2 className="type-ui font-semibold">Or try it with sample data</h2>
      <div className="grid gap-3 sm:grid-cols-2">
        {samples.map(({ name, description }) => (
          <a key={name} href={chatUrl(name)} className="flex items-center justify-between gap-3 rounded-md border border-input bg-background px-4 py-3 transition-colors hover:bg-accent">
            <span className="grid min-w-0">
              <b className="type-ui font-semibold">{name.charAt(0).toUpperCase() + name.slice(1).replaceAll("_", " ")}</b>
              <span className="type-small line-clamp-2 text-muted-foreground">{SAMPLE_NOTES[name] ?? description}</span>
            </span>
            <ArrowRight className="size-4 shrink-0" aria-hidden="true" />
          </a>
        ))}
      </div>
    </div>
  );
}
