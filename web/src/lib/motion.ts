import { useEffect, useRef, useState, type RefObject } from "react";

/** True from the first time the element is on screen. Pair it with .reveal or .join (index.css).
 *  foot: how far up from the bottom of the screen it has to be. */
export function useSeen<T extends Element>(foot = "-12%"): [RefObject<T | null>, boolean] {
  const ref = useRef<T>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const watch = new IntersectionObserver(([entry]) => { if (entry.isIntersecting) { setSeen(true); watch.disconnect(); } }, { rootMargin: `0px 0px ${foot} 0px` });
    watch.observe(ref.current!);
    return () => watch.disconnect();
  }, [foot]);
  return [ref, seen];
}

/** Which of `count` equal stretches of a tall section is on screen. The section holds its content with position: sticky. */
export function useBeat<T extends HTMLElement>(count: number) {
  const ref = useRef<T>(null);
  const [beat, setBeat] = useState(0);
  const room = () => ref.current!.offsetHeight - innerHeight;      // 0 with reduced motion: nothing is held
  useEffect(() => {
    let frame = 0;
    const read = () => {
      frame = 0;
      if (room() < innerHeight / 2) return;
      const done = -ref.current!.getBoundingClientRect().top / room();
      setBeat(Math.max(0, Math.min(count - 1, Math.floor(done * count))));
    };
    const onScroll = () => { frame ||= requestAnimationFrame(read); };
    addEventListener("scroll", onScroll, { passive: true });
    return () => { removeEventListener("scroll", onScroll); cancelAnimationFrame(frame); };
  }, [count]);
  const go = (i: number) => {
    if (room() < innerHeight / 2) return setBeat(i);
    scrollTo({ top: scrollY + ref.current!.getBoundingClientRect().top + ((i + 0.5) / count) * room(), behavior: "smooth" });
  };
  return { ref, beat, go };
}
