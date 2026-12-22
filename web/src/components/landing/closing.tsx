import { ArrowRight, ArrowUpRight } from "lucide-react";
import { Title } from "@/components/landing/title";
import { Button } from "@/components/ui/button";
import { chatUrl } from "@/lib/api";

const CODE = "https://github.com/Nimishthebest/pharma-semantic-sql";

/** Who made it and where to look next. The capsule comes back, its halves closing as the page ends. */
export function Closing() {
  return (
    <section className="bg-stage text-stage-foreground">
      <div className="relative z-2 mx-auto grid min-h-[min(100svh,940px)] w-full max-w-[1240px] content-between justify-items-center gap-4 px-4 pt-20 pb-16 text-center sm:px-8 md:pt-28 md:pb-20">
        <Title className="text-[clamp(40px,6.8vw,104px)] leading-[0.98] font-[650] tracking-[-0.045em] text-balance">Made by Nimish Shukla</Title>
        <div data-figure="closing" data-ground="stage" aria-hidden="true" className="h-[clamp(280px,48vh,460px)] w-full max-w-[860px]" />
        <div className="flex flex-wrap justify-center gap-3">
          <Button asChild size="lg" className="h-14 border-coral bg-coral px-8 text-[17px] text-coral-foreground hover:bg-coral/90 hover:text-coral-foreground"><a href={CODE}>View the code on GitHub<ArrowUpRight aria-hidden="true" /></a></Button>
          <Button asChild size="lg" variant="ghost" className="h-14 px-6 text-[17px] text-stage-foreground hover:bg-stage-line hover:text-stage-foreground"><a href={chatUrl("diabetes")}>Try sample data<ArrowRight aria-hidden="true" /></a></Button>
        </div>
      </div>
    </section>
  );
}
