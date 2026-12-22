import { ArrowRight, ArrowUp } from "lucide-react";
import { chatUrl } from "@/lib/api";

const HALF = "group/half flex min-h-[150px] flex-col justify-center gap-2 px-8 py-8 transition-[flex-grow] duration-500 ease-join focus-visible:outline-offset-[-8px] focus-visible:outline-stage-foreground sm:px-14 md:flex-1 md:hover:grow-[1.35] md:focus-visible:grow-[1.35]";

/** The capsule once more, as the two ways to start. The half you point at takes more of it. */
export function Closing() {
  return (
    <section className="bg-stage text-stage-foreground">
      <div className="mx-auto w-full max-w-[1440px] px-4 py-20 sm:px-8 md:py-28">
        <h2 className="text-center text-[clamp(38px,6.3vw,92px)] leading-none font-[650] tracking-[-0.042em] text-balance">Try it on your own numbers</h2>
        <div className="mt-10 flex gap-1.5 max-md:flex-col md:mt-16 md:h-[280px]">
          <a href="#upload" className={`${HALF} rounded-t-[56px] bg-capsule text-white md:rounded-l-[140px] md:rounded-tr-none md:pl-24`}>
            <span className="type-title flex items-center gap-4 max-sm:text-[30px]">Upload your data<ArrowUp className="size-8 shrink-0" aria-hidden="true" /></span>
            <span className="type-body text-white/85">Excel or CSV files</span>
          </a>
          <a href={chatUrl("diabetes")} className={`${HALF} rounded-b-[56px] bg-coral text-coral-foreground md:rounded-r-[140px] md:rounded-bl-none`}>
            <span className="type-title flex items-center gap-4 max-sm:text-[30px]">Open the sample<ArrowRight className="size-8 shrink-0" aria-hidden="true" /></span>
            <span className="type-body">Diabetes data, ready to ask</span>
          </a>
        </div>
      </div>
    </section>
  );
}
