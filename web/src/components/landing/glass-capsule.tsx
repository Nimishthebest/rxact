import { useEffect, useRef, useState } from "react";
import { BEADS, FRAGMENT, VERTEX } from "@/components/landing/capsule-shader";
import { DitherCapsule } from "@/components/dither-capsule";
import { useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";

const ARRIVE_S = 2.2;
const ease = (x: number) => { const t = Math.max(0, Math.min(1, x)); return 1 - (1 - t) ** 3; };

/** Where the beads end up: rows of seven, sorted by colour, and three in the round end. */
const SORTED = Array.from({ length: BEADS }, (_, i) => {
  const row = Math.floor(i / 7), k = i % 7;
  if (row === 4) return [1.84, 0.3 * Math.cos(k * 2.094 + 0.4), 0.3 * Math.sin(k * 2.094 + 0.4), 1];
  const angle = k * 1.0472 + row * 0.5236;
  return [-0.14 + row * 0.51, k === 6 ? 0 : 0.6 * Math.cos(angle), k === 6 ? 0 : 0.6 * Math.sin(angle), [0, 2, 1, 2][row]];
});
/** Where they start: the same places, dealt out at random (17 and 31 share no factor, so each is used once). */
const MIXED = SORTED.map((_, i) => SORTED[(i * 17 + 5) % BEADS]);

const rgb = (name: string) => {
  const n = parseInt(getComputedStyle(document.documentElement).getPropertyValue(name).trim().slice(1), 16);
  return [(n >> 16) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
};

/** Column-major rotation: roll about its own axis, then depth, then lean. */
function rotation(lean: number, depth: number, roll: number) {
  const [cz, sz, cy, sy, cx, sx] = [Math.cos(lean), Math.sin(lean), Math.cos(depth), Math.sin(depth), Math.cos(roll), Math.sin(roll)];
  return [cz * cy, sz * cy, -sy, cz * sy * sx - sz * cx, sz * sy * sx + cz * cx, cy * sx, cz * sy * cx + sz * sx, sz * sy * cx - cz * sx, cy * cx];
}

/** The opening picture: loose data goes in mixed up, the cap closes and it ends up in order. It leans towards the
 *  pointer, and scrolling rolls it and lifts the cap. Decorative. Reduced motion: one finished picture. */
export function GlassCapsule({ className }: { className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [failed, setFailed] = useState(false);
  const born = useRef(performance.now());              // kept when the theme changes, so it only arrives once
  const theme = useTheme();

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const gl = canvas.getContext("webgl2", { alpha: true, antialias: false, depth: false, powerPreference: "high-performance" });
    if (!gl) return setFailed(true);
    const program = gl.createProgram();
    for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
      const shader = gl.createShader(type)!;
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      if (!gl.isContextLost()) console.error(gl.getAttachedShaders(program)?.map((s) => gl.getShaderInfoLog(s)).join("\n"));
      return setFailed(true);
    }
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const corner = gl.getAttribLocation(program, "a");
    gl.enableVertexAttribArray(corner);
    gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
    const at = (name: string) => gl.getUniformLocation(program, name);
    const u = { centre: at("centre"), unit: at("unit"), turn: at("turn"), open: at("open"), samples: at("samples"), beads: at("beads") };
    gl.uniform3fv(at("berry"), rgb("--capsule"));
    gl.uniform3fv(at("coral"), rgb("--coral"));
    gl.uniform1f(at("night"), theme === "dark" ? 1 : 0);

    const reduced = matchMedia("(prefers-reduced-motion: reduce)"), desktop = matchMedia("(min-width: 1024px)");
    const beads = new Float32Array(BEADS * 4);
    let scale = Math.min(devicePixelRatio, 1.5), frame = 0, last = 0, slow = 0, visible = true;
    let aim = { x: 0, y: 0 };
    const lean = { x: 0, y: 0 };

    const resize = () => {
      canvas.width = Math.max(1, Math.round(canvas.clientWidth * scale));
      canvas.height = Math.max(1, Math.round(canvas.clientHeight * scale));
      gl.viewport(0, 0, canvas.width, canvas.height);
    };
    const draw = (now: number) => {
      const still = reduced.matches, t = still ? 99 : (now - born.current) / 1000, w = canvas.clientWidth, h = canvas.clientHeight;
      const gone = still ? 0 : Math.max(0, Math.min(1, -canvas.getBoundingClientRect().top / h));
      lean.x += (aim.x - lean.x) * 0.06;
      lean.y += (aim.y - lean.y) * 0.06;
      const wide = desktop.matches, size = wide ? Math.min(w * 0.142, h * 0.262, 250) : Math.min(w * 0.2, h * 0.12);
      const x = wide ? w * 0.755 : w * 0.56, y = wide ? h * 0.545 : h - size * 2.05;
      gl.uniform2f(u.centre, x * scale, (h - y) * scale);
      gl.uniform1f(u.unit, size * scale);
      gl.uniformMatrix3fv(u.turn, false, rotation(0.6 + lean.y * 0.1, -0.34 + lean.x * 0.16, (still ? 0.3 : 0.3 + t * 0.09) + gone * 2.4));
      gl.uniform1f(u.open, 1.05 * (1 - ease((t - 0.15) / 1.5)) + gone * 0.9);
      gl.uniform1i(u.samples, still || scale < 1.25 ? 2 : 1);
      for (let i = 0; i < BEADS; i++) {
        const k = ease((t - 0.55 - (i % 7) * 0.05) / (ARRIVE_S - 0.9));
        for (let c = 0; c < 3; c++) beads[i * 4 + c] = MIXED[i][c] + (SORTED[i][c] - MIXED[i][c]) * k;
        beads[i * 4 + 3] = SORTED[i][3];
      }
      gl.uniform4fv(u.beads, beads);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    };
    const loop = (now: number) => {
      frame = 0;
      draw(now);
      if (reduced.matches || !visible) return;
      // a slow graphics chip gets fewer dots rather than a jerky page
      slow = now - last > 26 && now - last < 250 ? slow + 1 : Math.max(0, slow - 1);
      last = now;
      if (slow > 20 && scale > 0.6) { scale *= 0.75; slow = 0; resize(); }
      frame = requestAnimationFrame(loop);
    };
    const start = () => { if (!frame) frame = requestAnimationFrame(loop); };

    const onScreen = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; if (visible) start(); });
    const onResize = new ResizeObserver(() => { resize(); draw(performance.now()); });
    const onPointer = (e: PointerEvent) => { if (e.pointerType === "mouse") aim = { x: e.clientX / innerWidth - 0.5, y: e.clientY / innerHeight - 0.5 }; };
    onScreen.observe(canvas);
    onResize.observe(canvas);
    addEventListener("pointermove", onPointer, { passive: true });
    reduced.addEventListener("change", start);
    return () => {
      cancelAnimationFrame(frame); onScreen.disconnect(); onResize.disconnect();
      removeEventListener("pointermove", onPointer); reduced.removeEventListener("change", start);
      gl.deleteProgram(program);
    };
  }, [theme]);

  if (failed) return <DitherCapsule className="absolute right-0 bottom-0 w-[min(80%,640px)]" />;
  return <canvas ref={ref} aria-hidden="true" className={cn("pointer-events-none", className)} />;
}
