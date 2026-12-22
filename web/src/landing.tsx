import type { ReactNode } from "react";
import { About, Stack } from "@/components/landing/about";
import { Architecture } from "@/components/landing/architecture";
import { Closing } from "@/components/landing/closing";
import { Dots } from "@/components/landing/dots/dots";
import { HeroFigures } from "@/components/landing/hero-figures";
import { Prescriptions } from "@/components/landing/prescriptions";
import { ALONE, BOTH, QUESTIONS, Scores } from "@/components/landing/scores";
import { Title } from "@/components/landing/title";
import { Mark } from "@/components/mark";
import { ThemeToggle } from "@/components/theme-toggle";
import { Upload } from "@/components/upload";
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
        <a href="/" className="type-ui flex items-center gap-2 text-[17px] font-semibold whitespace-nowrap"><Mark />Rxact</a>
        <nav aria-label="Sections" className="type-ui ml-auto flex gap-8 max-sm:hidden">
          <a href="#project" className="py-2 hover:text-primary">Project</a>
          <a href="#architecture" className="py-2 hover:text-primary">Architecture</a>
          <a href="#stack" className="py-2 hover:text-primary">Tech stack</a>
        </nav>
        <div className="max-sm:ml-auto"><ThemeToggle /></div>
      </header>

      <main>
        <section id="upload" className="daylight relative flex pt-[72px] min-h-[min(100svh,960px)] flex-col max-lg:min-h-[max(100svh,760px)]">
          <HeroFigures />
          <div className={cn(WRAP, "relative z-2 grid content-center gap-7 max-lg:pt-8 max-lg:pb-[330px] lg:flex-1 lg:pb-20")}>
            <h1 className="max-w-[8.6em] text-[clamp(38px,5.7vw,86px)] leading-[1] font-[650] tracking-[-0.042em]">Upload your data here to get started</h1>
            <p className="type-lead max-w-[25em]">Ask it questions in plain English. Every number comes from a definition you approved.</p>
            <div className="max-w-[460px]"><Upload /></div>
          </div>
        </section>

        <Section id="project" tint>
          <Title className={TITLE}>Ask pharma data in plain English, get numbers you can check</Title>
          <About />
        </Section>

        <Prescriptions />

        <section className="bg-coral text-coral-foreground">
          <div className={cn(WRAP, "relative z-2 py-20 md:py-32")}>
            <div className="grid items-end gap-x-16 gap-y-5 md:grid-cols-[3fr_2fr]">
              <Title className={TITLE}>{`${BOTH}% accurate.\nGenAI alone: ${ALONE}%.`}</Title>
              <p className="type-body">We gave the same {QUESTIONS} questions to an AI writing SQL on its own and to this system, one run each. An answer counts only when the whole result matches the checked one, or when it rightly asks back.</p>
            </div>
            <Scores />
            <p className="mt-12 text-[clamp(24px,3.3vw,46px)] leading-tight font-[650] tracking-[-0.03em] text-balance">AI is an assistant to the analytics stack, not a replacement.</p>
            <p className="type-ui mt-6 max-w-[62em] font-normal">24 everyday questions and 21 harder ones. On harder questions the two are nearly level: the gain comes from definitions. Another 5 questions have no single number to check, and this system asked back or declined on 4 of them. Diabetes sample data, December 2026.</p>
          </div>
        </section>

        <Section id="architecture" tint>
          <Title className={TITLE}>{"The compiler writes the SQL.\nGenAI is the backup."}</Title>
          <p className={LEAD}>Every question tries the compiler first. GenAI writes the SQL only as a fallback, when no approved metric covers the question. Pick one and scroll to follow it.</p>
          <Architecture />
        </Section>

        <Section id="stack">
          <Title className={TITLE}>What it’s built with</Title>
          <Stack />
        </Section>

        <Closing />
      </main>

      <footer className={cn(WRAP, "py-8")}>
        <p className="type-small text-muted-foreground">All brands, prescribers and numbers in the sample data are fictional.</p>
      </footer>
    </div>
  );
}
