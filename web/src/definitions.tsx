import { useCallback, useEffect, useRef, useState } from "react";
import { Files } from "@/components/definitions/files";
import type { Edits } from "@/components/definitions/parts";
import type { Answers } from "@/components/definitions/questions";
import { ReviewScreen } from "@/components/definitions/review";
import { DitherCapsule } from "@/components/dither-capsule";
import { Mark } from "@/components/mark";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { approve, chatUrl, getUpload, startDraft, title, type MetricEdit, type Question, type Upload } from "@/lib/api";

const NAME = new URLSearchParams(location.search).get("name") ?? "";
const POLL_MS = 1200;

/** An uploaded dataset on its way to the chat. The server holds the step, so a refresh picks up where things stand:
 *  uploaded -> drafting -> review -> approved. Edits and answers live here so they outlast a new draft. */
export function Definitions() {
  const [upload, setUpload] = useState<Upload | null>(null);
  const [failure, setFailure] = useState("");
  const [edits, setEdits] = useState<Edits>({});
  const [answers, setAnswers] = useState<Answers>({});
  const leaving = useRef(false);

  const load = useCallback(async () => {
    setFailure("");
    try { setUpload(await getUpload(NAME)); } catch (e) { setFailure((e as Error).message); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const status = upload?.status;
  useEffect(() => {
    if (status === "approved") { leaving.current = true; location.replace(chatUrl(NAME)); }
    if (status !== "drafting" || failure) return;
    let timer = 0, stopped = false;
    const poll = async () => {
      try {
        const next = await getUpload(NAME);
        if (stopped) return;
        if (next.status === "review" && !next.error) setAnswers({});      // they are in the new draft
        setUpload(next);
        if (next.status === "drafting") timer = window.setTimeout(poll, POLL_MS);
      } catch (e) {
        if (!stopped) setFailure((e as Error).message);
      }
    };
    timer = window.setTimeout(poll, POLL_MS);
    return () => { stopped = true; clearTimeout(timer); };
  }, [status, failure]);

  const unsaved = Object.keys(edits).length > 0 || Object.keys(answers).length > 0;
  useEffect(() => {
    if (!unsaved) return;
    const warn = (e: BeforeUnloadEvent) => { if (!leaving.current) e.preventDefault(); };
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [unsaved]);

  const draft = async (body: { notes?: string; answers?: Question[] }) => { setUpload(await startDraft(NAME, body)); };
  const save = async (body: { metrics: MetricEdit[] } | { layer_yaml: string }) => {
    await approve(NAME, body);
    leaving.current = true;
    location.replace(chatUrl(NAME));
  };

  if (failure) {
    return (
      <Plain>
        <h1 className="type-title">That didn’t work</h1>
        <p role="alert" className="type-body">{failure}</p>
        <div className="flex flex-wrap gap-3">
          <Button variant="primary" onClick={load}>Try again</Button>
          <Button asChild><a href="/#upload">Upload other files</a></Button>
        </div>
      </Plain>
    );
  }
  if (!upload || status === "approved") return <Waiting heading={upload ? "Opening your chat" : "Opening your data"} />;
  if (status === "drafting") return <Waiting heading={upload.step || "Reading your columns"} timed />;
  if (upload.review) return <ReviewScreen upload={upload} review={upload.review} {...{ edits, setEdits, answers, setAnswers }} onDraft={draft} onApprove={save} />;
  return <Plain><Files upload={upload} onDraft={draft} onApprove={save} /></Plain>;
}

function Plain({ children }: { children: React.ReactNode }) {
  return (
    <>
      <header className="flex h-16 items-center gap-3 border-b px-4 sm:px-6">
        <a href="/" className="type-ui flex items-center gap-2 font-semibold whitespace-nowrap"><Mark />Pharma Semantic SQL</a>
        <p className="type-ui min-w-0 truncate text-muted-foreground max-sm:hidden">{title(NAME)}</p>
        <div className="ml-auto"><ThemeToggle /></div>
      </header>
      <main className="mx-auto grid w-full max-w-[720px] gap-6 px-4 py-12 sm:px-6">{children}</main>
    </>
  );
}

function Waiting({ heading, timed }: { heading: string; timed?: boolean }) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const started = Date.now(), timer = setInterval(() => setSeconds(Math.round((Date.now() - started) / 1000)), 1000);
    return () => clearInterval(timer);
  }, []);
  return (
    <Plain>
      <div className="grid justify-items-center gap-3 text-center">
        <DitherCapsule className="w-[280px]" />
        <h1 role="status" className="type-heading">{heading}</h1>
        {timed && <p className="type-ui text-muted-foreground">This usually takes one to two minutes. {seconds} s so far.</p>}
      </div>
    </Plain>
  );
}
