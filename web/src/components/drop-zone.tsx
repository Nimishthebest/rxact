import { cn } from "@/lib/utils";

/** The upload button: a big target whose files fan out on hover, on keyboard focus and while files are dragged over the
 *  page (.drop-zone in index.css). */
export function DropZone({ over, onFiles }: { over: boolean; onFiles: (files: FileList) => void }) {
  return (
    <label data-over={over || undefined}
      className="drop-zone relative grid cursor-pointer justify-items-center gap-5 rounded-[32px] bg-(--drop) px-6 pt-11 pb-8 text-center text-stage-foreground focus-within:outline-3 focus-within:outline-offset-4 focus-within:outline-ring">
      <input type="file" multiple accept=".xlsx,.xlsm,.csv" aria-label="Upload your data. Excel or CSV, several files at once" className="absolute inset-0 z-1 size-full cursor-pointer opacity-0"
        onChange={(e) => { if (e.target.files) onFiles(e.target.files); e.target.value = ""; }} />
      <svg aria-hidden="true" className="absolute inset-0 size-full"><rect x="9" y="9" rx="24" fill="none" strokeWidth="2" className="edge stroke-current" /></svg>
      <span aria-hidden="true" className="relative h-[84px] w-[68px]"><Sheet label="CSV" className="left" /><Sheet label="XLSX" className="right" /><Sheet className="front" /></span>
      <span className="grid gap-1">
        <span className="grid text-[clamp(22px,2vw,27px)] leading-tight font-[650] tracking-[-0.02em] *:col-start-1 *:row-start-1">
          <span className="before">Upload your data</span>
          <span aria-hidden="true" className="after">{over ? "Let go to add them" : "Drop files or click"}</span>
        </span>
        <span className="type-ui font-normal opacity-85">Excel or CSV, several at once</span>
      </span>
    </label>
  );
}

/** A page with a folded corner. The front one carries the arrow instead of a file type. */
const Sheet = ({ label, className }: { label?: string; className: string }) => (
  <svg viewBox="0 0 68 84" className={cn("sheet absolute inset-0 size-full", className)}>
    <path d="M10 1H45L67 23V74A9 9 0 0 1 58 83H10A9 9 0 0 1 1 74V10A9 9 0 0 1 10 1Z" strokeWidth="2" className={cn("stroke-(--drop)", label ? "fill-[#ecc9c4]" : "fill-[#fff4f2]")} />
    <path d="M45 1V14A9 9 0 0 0 54 23H67Z" className="fill-[#e88a78]" />
    {label ? <text x="34" y="62" textAnchor="middle" className="fill-[#3a0a20] text-[15px] font-bold">{label}</text>
      : <path d="M34 66V38M23 48L34 37L45 48" fill="none" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" className="stroke-[#8a1246]" />}
  </svg>
);
