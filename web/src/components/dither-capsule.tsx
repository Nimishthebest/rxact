import { useEffect, useRef } from "react";
import { useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";

// 8x8 ordered dither: a dot is drawn where the capsule's shade is above the threshold for that spot.
const BAYER = [0, 32, 8, 40, 2, 34, 10, 42, 48, 16, 56, 24, 50, 18, 58, 26, 12, 44, 4, 36, 14, 46, 6, 38, 60, 28, 52, 20, 62, 30, 54, 22,
  3, 35, 11, 43, 1, 33, 9, 41, 51, 19, 59, 27, 49, 17, 57, 25, 15, 47, 7, 39, 13, 45, 5, 37, 63, 31, 55, 23, 61, 29, 53, 21];
const CELL = 5;           // px per dot
const FRAME_MS = 50;

/** The logo capsule drawn in dots, turning slowly in the light. Decorative; still with reduced motion or off screen. */
export function DitherCapsule({ className }: { className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const theme = useTheme();

  useEffect(() => {
    const canvas = ref.current!, ctx = canvas.getContext("2d")!;
    const css = getComputedStyle(canvas), berry = css.getPropertyValue("--berry").trim(), coral = css.getPropertyValue("--coral").trim();
    const reduced = matchMedia("(prefers-reduced-motion: reduce)"), started = performance.now();
    let columns = 0, rows = 0, frame = 0, last = 0, visible = true;

    const resize = () => {
      const box = canvas.getBoundingClientRect();
      columns = Math.max(8, Math.round(box.width / CELL));
      rows = Math.max(8, Math.round(box.height / CELL));
      canvas.width = columns * CELL;
      canvas.height = rows * CELL;
    };

    const draw = (t: number) => {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      const tilt = -0.72 + Math.sin(t * 0.25) * 0.07, cos = Math.cos(tilt), sin = Math.sin(tilt);
      const size = Math.min(columns, rows), half = size * 0.235, radius = size * 0.205, gap = size * 0.018;
      const light = 2.3 + Math.sin(t * 0.4) * 0.55, lx = Math.cos(light) * 0.62, ly = -Math.sin(light) * 0.62, lz = 0.78;
      for (let y = 0; y < rows; y++) for (let x = 0; x < columns; x++) {
        const dx = x - columns / 2, dy = y - rows / 2, u = dx * cos + dy * sin, v = dy * cos - dx * sin;
        if (Math.abs(u) < gap) continue;
        const along = u - Math.max(-half, Math.min(half, u)), distance = Math.hypot(along, v) / radius;
        let shade: number;
        if (distance < 1) {
          const nx = along / radius, ny = v / radius, nz = Math.sqrt(1 - distance * distance);
          const lit = Math.max(0, (nx * cos - ny * sin) * lx + (nx * sin + ny * cos) * ly + nz * lz);
          shade = 1.12 - lit ** 2.6 * 0.98;
        } else {
          shade = 0.34 * Math.exp(-(distance - 1) * 4.2);      // dots scattering off the edge
        }
        if (shade > (BAYER[(y % 8) * 8 + (x % 8)] + 0.5) / 64) {
          ctx.fillStyle = u < 0 ? berry : coral;
          ctx.fillRect(x * CELL, y * CELL, CELL - 1, CELL - 1);
        }
      }
    };

    const now = () => (reduced.matches ? 0 : (performance.now() - started) / 1000);
    const loop = (time: number) => {
      frame = 0;
      if (reduced.matches) return draw(0);
      if (time - last > FRAME_MS) { last = time; draw(now()); }
      if (visible) frame = requestAnimationFrame(loop);
    };
    const start = () => { if (!frame) frame = requestAnimationFrame(loop); };

    resize();
    draw(now());
    const onScreen = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; if (visible) start(); });
    const onResize = new ResizeObserver(() => { resize(); draw(now()); });
    onScreen.observe(canvas);
    onResize.observe(canvas);
    reduced.addEventListener("change", start);
    return () => { cancelAnimationFrame(frame); onScreen.disconnect(); onResize.disconnect(); reduced.removeEventListener("change", start); };
  }, [theme]);

  return <canvas ref={ref} aria-hidden="true" className={cn("pointer-events-none block aspect-square", className)} />;
}
