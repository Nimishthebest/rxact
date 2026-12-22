import type { ReactNode } from "react";
import { Closing } from "@/components/landing/closing";
import { Demo } from "@/components/landing/demo";
import { GlassCapsule } from "@/components/landing/glass-capsule";
import { Halves } from "@/components/landing/halves";
import { HowItWorks } from "@/components/landing/how-it-works";
import { Privacy } from "@/components/landing/privacy";
import { QUESTIONS, Scores } from "@/components/landing/scores";
import { ThreeShares } from "@/components/landing/three-shares";
import { Mark } from "@/components/mark";
import { ThemeToggle } from "@/components/theme-toggle";
import { Upload } from "@/components/upload";
import { chatUrl } from "@/lib/api";
import { cn } from "@/lib/utils";

const WRAP = "mx-auto w-full max-w-[1240px] px-4 sm:px-8";
const TITLE = "type-title max-w-[17em] text-balance max-sm:text-[30px]";
const LEAD = "type-lead mt-4 max-w-[42em] text-muted-foreground";

const Section = ({ id, tint, children }: { id?: string; tint?: boolean; children: ReactNode }) => (
  <section id={id} className={cn(tint && "border-y bg-sidebar")}><div className={cn(WRAP, "py-16 md:py-28")}>{children}</div></section>
);

export function Landing() {
  return (
    <div className="relative overflow-x-clip">
      <header className={cn(WRAP, "absolute inset-x-0 top-0 z-10 flex min-h-[72px] items-center gap-4 sm:gap-8")}>
        <a href="/" className="type-ui flex items-center gap-2 text-[17px] font-semibold whitespace-nowrap"><Mark />Pharma Semantic SQL</a>
        <nav aria-label="Sections" className="type-ui ml-auto flex gap-8 max-sm:hidden">
          <a href="#demo" className="py-2 hover:text-primary">See it work</a>
          <a href="#how" className="py-2 hover:text-primary">How it works</a>
          <a href="#privacy" className="py-2 hover:text-primary">Privacy</a>
        </nav>
        <div className="max-sm:ml-auto"><ThemeToggle /></div>
      </header>

      <main>
        <section id="upload" className="daylight relative isolate flex pt-[72px] min-h-[min(100svh,960px)] flex-col max-lg:min-h-[max(100svh,760px)]">
          <GlassCapsule className="absolute inset-0 -z-10 size-full" />
          <div className={cn(WRAP, "grid content-center gap-7 max-lg:pt-8 max-lg:pb-[330px] lg:flex-1 lg:pb-20")}>
            <h1 className="max-w-[8.6em] text-[clamp(38px,5.7vw,86px)] leading-[1] font-[650] tracking-[-0.042em]">Upload your data here to get started</h1>
            <p className="type-lead max-w-[25em]">Ask it questions in plain English. Every number comes from a definition you approved.</p>
            <div className="max-w-[540px]"><Upload /></div>
          </div>
        </section>

        <Section id="demo" tint>
          <h2 className={TITLE}>Ask a question, get a number you can check</h2>
          <p className={LEAD}>Three questions on the diabetes sample data. Switch the chart, or open the SQL behind it.</p>
          <Demo />
          <p className="type-body mt-6 text-center text-muted-foreground">There’s an immunology sample too. <a href={chatUrl("immunology")} className="font-semibold text-foreground underline decoration-input underline-offset-4 hover:decoration-current">Ask about Dermavio</a></p>
        </Section>

        <Section id="why">
          <h2 className={cn(TITLE, "mx-auto text-center")}>Stop arguing about whose number is right</h2>
          <Halves />
        </Section>

        <ThreeShares />

        <Section>
          <div className="grid items-center gap-12 md:grid-cols-2 md:gap-16">
            <div className="grid gap-4">
              <h2 className={TITLE}>Definitions took it from 16 right to 24, out of {QUESTIONS}</h2>
              <p className="type-body max-w-[34em]">The same {QUESTIONS} questions went to an AI writing SQL on its own and to this system. An answer counts only when the whole result matches one checked by hand.</p>
              <p className="type-body max-w-[34em]">Four of the seven misses are questions no definition covers. Those answers always carry a warning.</p>
            </div>
            <Scores />
          </div>
        </Section>

        <Section id="how" tint>
          <h2 className={TITLE}>AI reads, code calculates</h2>
          <p className={LEAD}>Your approved metrics come first. AI writes SQL only when none of them covers the question, and that SQL goes through the same checks.</p>
          <HowItWorks />
        </Section>

        <Section id="privacy">
          <h2 className={TITLE}>Know what leaves your computer</h2>
          <p className={LEAD}>Results can contain rows from your data, so don’t upload anything that identifies a patient.</p>
          <Privacy />
        </Section>

        <Closing />
      </main>

      <footer className={cn(WRAP, "flex flex-wrap items-center justify-between gap-x-8 gap-y-2 py-8")}>
        <p className="type-subheading">Made by Nimish Shukla</p>
        <p className="type-small text-muted-foreground">All brands, prescribers and numbers in the sample data are fictional.</p>
      </footer>
    </div>
  );
}
