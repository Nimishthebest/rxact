import type { ReactNode } from "react";
import { Closing } from "@/components/landing/closing";
import { Demo } from "@/components/landing/demo";
import { Dots } from "@/components/landing/dots/dots";
import { HeroFigures } from "@/components/landing/hero-figures";
import { HowItWorks } from "@/components/landing/how-it-works";
import { Journey } from "@/components/landing/journey";
import { Prescriptions } from "@/components/landing/prescriptions";
import { Privacy } from "@/components/landing/privacy";
import { QUESTIONS, Scores } from "@/components/landing/scores";
import { Settled } from "@/components/landing/settled";
import { Title } from "@/components/landing/title";
import { Mark } from "@/components/mark";
import { ThemeToggle } from "@/components/theme-toggle";
import { Upload } from "@/components/upload";
import { chatUrl } from "@/lib/api";
import { cn } from "@/lib/utils";

const WRAP = "mx-auto w-full max-w-[1240px] px-4 sm:px-8";
const TITLE = "max-w-[15em] text-[clamp(32px,5vw,68px)] leading-[1.02] font-[650] tracking-[-0.038em] text-balance";
const LEAD = "type-lead mt-4 max-w-[42em] text-muted-foreground";

const Section = ({ id, tint, children }: { id?: string; tint?: boolean; children: ReactNode }) => (
  <section id={id} className={cn(tint && "border-y bg-sidebar")}><div className={cn(WRAP, "relative z-2 py-20 md:py-32")}>{children}</div></section>
);

export function Landing() {
  return (
    <div className="relative overflow-x-clip">
      <Dots />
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
        <section id="upload" className="daylight relative flex pt-[72px] min-h-[min(100svh,960px)] flex-col max-lg:min-h-[max(100svh,760px)]">
          <HeroFigures />
          <div className={cn(WRAP, "relative z-2 grid content-center gap-7 max-lg:pt-8 max-lg:pb-[330px] lg:flex-1 lg:pb-20")}>
            <h1 className="max-w-[8.6em] text-[clamp(38px,5.7vw,86px)] leading-[1] font-[650] tracking-[-0.042em]">Upload your data here to get started</h1>
            <p className="type-lead max-w-[25em]">Ask it questions in plain English. Every number comes from a definition you approved.</p>
            <div className="max-w-[540px]"><Upload /></div>
          </div>
        </section>

        <Section id="demo" tint>
          <Title className={TITLE}>Ask a question, get a number you can check</Title>
          <Demo />
          <p className="type-body mt-6 text-center text-muted-foreground">There’s an immunology sample too. <a href={chatUrl("immunology")} className="font-semibold text-foreground underline decoration-input underline-offset-4 hover:decoration-current">Ask about Dermavio</a></p>
        </Section>

        <Prescriptions />

        <Section id="why">
          <Title className={TITLE}>Settle it once, then stop arguing</Title>
          <Settled />
        </Section>

        <Journey />

        <section className="bg-coral text-coral-foreground">
          <div className={cn(WRAP, "relative z-2 py-20 md:py-32")}>
            <div className="grid items-end gap-x-16 gap-y-5 md:grid-cols-[3fr_2fr]">
              <Title className={TITLE}>{`Definitions took it from 16 right to 24, out of ${QUESTIONS}`}</Title>
              <p className="type-body">We gave the same {QUESTIONS} questions to an AI writing SQL on its own and to this system. An answer counts only when the whole result matches one checked by hand.</p>
            </div>
            <Scores />
            <p className="type-ui mt-10 font-normal">Four of the seven misses are questions no definition covers, and those answers always carry a warning. Diabetes sample data, December 2026.</p>
          </div>
        </section>

        <section id="how" data-theme="dark" className="bg-stage text-foreground">
          <div className={cn(WRAP, "relative z-2 py-20 md:py-32")}>
            <Title className={TITLE}>AI reads, code calculates</Title>
            <p className={LEAD}>Your approved metrics come first. AI writes SQL only when none of them covers the question, and that SQL goes through the same checks.</p>
            <HowItWorks />
          </div>
        </section>

        <Section id="privacy">
          <Title className={TITLE}>Know what leaves your computer</Title>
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
