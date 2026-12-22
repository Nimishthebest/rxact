import { useEffect, useState } from "react";
import { Pause, Play } from "lucide-react";
import { Button } from "@/components/ui/button";

const FIGURES = [["capsule", "a capsule"], ["aspirin", "an aspirin molecule"], ["blister", "a blister pack"], ["dna", "a strand of DNA"], ["bottle", "a pill bottle"]];
const EACH_MS = 5200;

/** The place beside the headline where the dots stand, going from one thing in a pharmacy to the next. */
export function HeroFigures() {
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(() => !matchMedia("(prefers-reduced-motion: reduce)").matches);
  useEffect(() => {
    if (!playing) return;
    const timer = setInterval(() => { if (scrollY < innerHeight * 0.6 && !document.hidden) setAt((i) => (i + 1) % FIGURES.length); }, EACH_MS);
    return () => clearInterval(timer);
  }, [playing]);
  return (
    <>
      <div data-figure={FIGURES[at][0]} role="img" aria-label={`Dots forming ${FIGURES[at][1]}`}
        className="absolute right-[2%] bottom-3 h-[330px] w-[96%] lg:top-[84px] lg:right-[-3%] lg:bottom-6 lg:h-auto lg:w-[57%]" />
      <Button variant="ghost" size="icon" onClick={() => setPlaying(!playing)} aria-label={playing ? "Stop changing shapes" : "Change shapes"}
        className="absolute right-4 bottom-4 z-3 sm:right-8">{playing ? <Pause aria-hidden="true" /> : <Play aria-hidden="true" />}</Button>
    </>
  );
}
