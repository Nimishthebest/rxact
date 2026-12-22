import { useEffect, useRef, useState, type FormEvent } from "react";
import { ArrowRight, FileSpreadsheet, Upload as UploadIcon, X } from "lucide-react";
import { Problem } from "@/components/problem";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { chatUrl, definitionsUrl, startDraft, uploadFiles } from "@/lib/api";
import { cn } from "@/lib/utils";

const TYPES = /\.(xlsx|xlsm|csv)$/i;

/** Choose files, name them, then upload and start the draft. The definitions page takes over from there. */
export function Upload() {
  const [files, setFiles] = useState<File[]>([]);
  const [name, setName] = useState("");
  const [notes, setNotes] = useState("");
  const [over, setOver] = useState(false);             // files are being dragged over the page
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
      await startDraft(dataset, { notes: notes.trim() });
      location.href = definitionsUrl(dataset);
    } catch (error) {
      setProblem((error as Error).message);
      setWorking("");
    }
  }

  // The whole page takes a drop, so a near miss never makes the browser open the file instead.
  const drop = useRef<(files: FileList) => void>(() => {});
  drop.current = (list) => { if (!working) add(list); };
  useEffect(() => {
    const files = (e: DragEvent) => e.dataTransfer?.types.includes("Files") ?? false;
    const onOver = (e: DragEvent) => { if (files(e)) { e.preventDefault(); setOver(true); } };
    const onLeave = (e: DragEvent) => { if (!e.relatedTarget) setOver(false); };
    const onDrop = (e: DragEvent) => { if (files(e)) { e.preventDefault(); setOver(false); drop.current(e.dataTransfer!.files); scrollTo({ top: 0, behavior: "smooth" }); } };
    addEventListener("dragover", onOver); addEventListener("dragleave", onLeave); addEventListener("drop", onDrop);
    return () => { removeEventListener("dragover", onOver); removeEventListener("dragleave", onLeave); removeEventListener("drop", onDrop); };
  }, []);
  const chosen = files.length > 0;

  return (
    <div className={cn("grid gap-3", chosen && "rounded-lg border bg-card p-4 shadow-raised sm:p-6")}>
      {over && <div className="pointer-events-none fixed inset-3 z-30 grid place-items-center rounded-lg border-2 border-dashed border-primary bg-background/95"><p className="type-title">Drop your files here</p></div>}
      <div className="flex flex-wrap items-center gap-3">
        <label className={cn("relative rounded-md focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-ring", working ? "opacity-50" : "cursor-pointer")}>
          <input type="file" multiple accept=".xlsx,.xlsm,.csv" disabled={!!working} className="absolute inset-0 size-full cursor-[inherit] opacity-0"
            onChange={(e) => { if (e.target.files) add(e.target.files); e.target.value = ""; }} />
          <Button asChild variant={chosen ? "outline" : "primary"} size="lg" className={cn(!chosen && "h-14 px-8 text-[17px]")}><span><UploadIcon aria-hidden="true" />{chosen ? "Add more files" : "Choose files"}</span></Button>
        </label>
        {!chosen && <Button asChild size="lg" variant="ghost" className="h-14 px-5 text-[17px] text-foreground max-sm:-ml-5"><a href={chatUrl("diabetes")}>Try sample data<ArrowRight aria-hidden="true" /></a></Button>}
      </div>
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
      <p className={cn("type-small text-muted-foreground", !chosen && "max-w-[25em]")}>Excel or CSV, up to 100 MB. Results are sent to Claude, so leave out anything that identifies a patient.</p>
    </div>
  );
}
