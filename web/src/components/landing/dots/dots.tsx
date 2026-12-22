import { useEffect, useRef } from "react";
import { COUNT, figure, type Figure } from "@/components/landing/dots/figures";
import { useTheme } from "@/lib/theme";

const VERTEX = `#version 300 es
in vec2 at; in float r; in vec4 c; uniform vec2 size; out vec4 colour; out float radius;
void main() { gl_Position = vec4(at / size * vec2(2., -2.) + vec2(-1., 1.), 0., 1.); radius = r; gl_PointSize = 2. * r + 2.; colour = c; }`;
const FRAGMENT = `#version 300 es
precision mediump float; in vec4 colour; in float radius; out vec4 o;
void main() { float d = length(gl_PointCoord - .5) * (2. * radius + 2.); float a = colour.a * clamp(radius - d + .5, 0., 1.); o = vec4(colour.rgb * a, a); }`;

const SWEEP_S = 0.55;         // from the first dot leaving to the last
const REACH = 95;             // px around the pointer that dots keep clear of
const LIGHT = [-0.42, 0.66, 0.62];

type RGB = [number, number, number];
/** The colours of berry, coral and quiet dots, on the page and on the dark stage. */
const PALETTE: Record<"light" | "dark" | "stage", RGB[]> = {
  light: [[138, 18, 70], [255, 118, 94], [178, 148, 163]],
  dark: [[214, 84, 142], [255, 138, 115], [122, 90, 107]],
  stage: [[214, 84, 142], [255, 138, 115], [143, 72, 104]],
};
const STRIDE = 7;             // x, y, radius, r, g, b, a

/** One set of dots for the whole page, on a canvas behind the words. Any element with data-figure="name" is a place where
 *  they can stand: whichever is most on screen gets them, and changing its data-figure makes them re-form.
 *  data-ground="stage" picks the dark stage's colours. Reduced motion: they are simply there. */
export function Dots() {
  const ref = useRef<HTMLCanvasElement>(null);
  const theme = useTheme();

  useEffect(() => {
    const canvas = ref.current!, gl = canvas.getContext("webgl2", { alpha: true, antialias: false, depth: false, premultipliedAlpha: true });
    const flat2d = gl ? null : canvas.getContext("2d");
    if (gl) {
      const program = gl.createProgram();
      for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
        const shader = gl.createShader(type)!;
        gl.shaderSource(shader, source); gl.compileShader(shader); gl.attachShader(program, shader);
      }
      gl.linkProgram(program); gl.useProgram(program);
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ARRAY_BUFFER, COUNT * STRIDE * 4, gl.DYNAMIC_DRAW);
      for (const [name, size, offset] of [["at", 2, 0], ["r", 1, 2], ["c", 4, 3]] as const) {
        const where = gl.getAttribLocation(program, name);
        gl.enableVertexAttribArray(where); gl.vertexAttribPointer(where, size, gl.FLOAT, false, STRIDE * 4, offset * 4);
      }
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      canvas.dataset.program = "ready";
    }

    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    const x = new Float32Array(COUNT), y = new Float32Array(COUNT), vx = new Float32Array(COUNT), vy = new Float32Array(COUNT);
    const look = new Float32Array(COUNT * 5);                                 // radius, r, g, b, a as they are now
    const tx = new Float32Array(COUNT), ty = new Float32Array(COUNT), tz = new Float32Array(COUNT), tr = new Float32Array(COUNT);
    const out = new Float32Array(COUNT * STRIDE), seed = Float32Array.from({ length: COUNT }, () => Math.random());
    const slots = [...document.querySelectorAll<HTMLElement>("[data-figure]")];
    const depth = new Float32Array(160 * 160);
    let slot: HTMLElement | null = null, name = "", changed = 0, cx = 0, cy = 0, last = 0, frame = 0, dpr = 1, fresh = true, empty = false;
    let mouse = { x: -999, y: -999 };

    const resize = () => {
      dpr = Math.min(devicePixelRatio, 2);
      canvas.width = Math.round(innerWidth * dpr); canvas.height = Math.round(innerHeight * dpr);
      gl?.viewport(0, 0, canvas.width, canvas.height);
      if (gl) gl.uniform2f(gl.getUniformLocation(gl.getParameter(gl.CURRENT_PROGRAM), "size"), canvas.width, canvas.height);
      wake();
    };

    /** Where every dot of a figure belongs right now, relative to the middle of its place. */
    const place = (f: Figure, w: number, h: number, t: number, dark: boolean, progress: number) => {
      if (f.flat) {
        for (let i = 0; i < COUNT; i++) { tx[i] = f.p[i * 3]; ty[i] = f.p[i * 3 + 1]; tr[i] = f.on[i] ? f.gap * 0.39 : 0; }
        return;
      }
      const { lean, pitch, yaw, swing, spin, roll, fit } = f.pose, scale = Math.min((Math.min(w, h) / 2) * fit, w * (name === "closing" ? 0.49 : 1)), near = reduced.matches ? 0 : 1;
      const px = near * Math.max(-0.5, Math.min(0.5, (mouse.x - cx) / innerWidth)) * (mouse.x > -900 ? 0.5 : 0), py = near * Math.max(-0.5, Math.min(0.5, (mouse.y - cy) / innerHeight)) * (mouse.x > -900 ? 0.35 : 0);
      const turn = yaw + swing * Math.sin(t * 0.55) + px + (Math.abs(spin) > 0 && lean < 0 ? t * spin : 0), around = roll + (spin && lean > 0 ? t * spin : 0);
      const [cl, sl, cp, sp, ct, st, ca, sa] = [Math.cos(lean), Math.sin(lean), Math.cos(pitch + py), Math.sin(pitch + py), Math.cos(turn), Math.sin(turn), Math.cos(around), Math.sin(around)];
      const spread = f.gap * scale, cell = Math.max(5, spread * 1.7), half = 80, apart = name === "closing" ? (1 - progress) * 0.75 : 0;
      const rot = (a: number, b: number, c: number) => {
        const b1 = b * ca - c * sa, c1 = b * sa + c * ca, a2 = a * ct + c1 * st, c2 = c1 * ct - a * st, b3 = b1 * cp - c2 * sp, c3 = b1 * sp + c2 * cp;
        rx = a2 * cl - b3 * sl; ry = a2 * sl + b3 * cl; rz = c3;
      };
      let rx = 0, ry = 0, rz = 0;
      depth.fill(-9);
      for (let i = 0; i < COUNT; i++) {
        const j = i * 3;
        rot(f.n[j], f.n[j + 1], f.n[j + 2]);
        const facing = rz, lit = Math.max(0, rx * LIGHT[0] + ry * LIGHT[1] + rz * LIGHT[2]);
        rot(f.p[j] + (apart ? (f.c[i] === 0 ? -apart : apart) : 0), f.p[j + 1], f.p[j + 2]);
        const lens = 1 / (1 - rz * 0.16);
        tx[i] = rx * scale * lens; ty[i] = -ry * scale * lens; tz[i] = rz;
        const tone = dark ? 0.2 + 0.85 * lit ** 1.3 : 1.12 - 0.95 * lit ** 2.2;                  // light is where dots shrink on white and grow on dark
        tr[i] = facing > 0.02 ? spread * 0.5 * tone * lens * Math.min(1, 0.55 + facing * 1.5) : 0;
        if (facing > 0.1) {
          const at = (Math.floor(ty[i] / cell) + half) * 160 + Math.floor(tx[i] / cell) + half;
          if (at >= 0 && at < depth.length && rz > depth[at]) depth[at] = rz;
        }
      }
      for (let i = 0; i < COUNT; i++) {                                                          // what stands behind something is hidden
        const at = (Math.floor(ty[i] / cell) + half) * 160 + Math.floor(tx[i] / cell) + half;
        if (at >= 0 && at < depth.length && tz[i] < depth[at] - 0.14) tr[i] = 0;
      }
    };
    const hold = { x: new Float32Array(COUNT), y: new Float32Array(COUNT), r: new Float32Array(COUNT) };

    const draw = (now: number) => {
      const t = now / 1000, dt = Math.min(0.034, last ? t - last : 0.016), still = reduced.matches;
      last = t;
      let best = 0.22, next: HTMLElement | null = null, box: DOMRect | null = null;
      for (const el of slots) {
        const b = el.getBoundingClientRect(), seen = Math.max(0, Math.min(b.bottom, innerHeight) - Math.max(b.top, 0)) / Math.min(b.height, innerHeight);
        if (b.width && seen > best) { best = seen; next = el; box = b; }
      }
      const wanted = next?.dataset.figure ?? "";
      if (next && box) {
        const mx = box.left + box.width / 2, my = box.top + box.height / 2;
        if (next !== slot || wanted !== name) {
          if (next !== slot && slot) {                                                          // keep the dots where they are on screen, at most a screen away
            const ox = cx - mx, oy = Math.max(-innerHeight, Math.min(innerHeight, cy - my));
            for (let i = 0; i < COUNT; i++) { x[i] += ox; y[i] += oy; hold.x[i] += ox; hold.y[i] += oy; }
          }
          for (let i = 0; i < COUNT; i++) { hold.x[i] = x[i]; hold.y[i] = y[i]; hold.r[i] = look[i * 5]; }
          slot = next; name = wanted; changed = t;
        }
        cx = mx; cy = my;
      }
      empty = !next;
      const stage = slot?.dataset.ground === "stage", dark = stage || theme === "dark", colours = PALETTE[stage ? "stage" : theme === "dark" ? "dark" : "light"];
      if (!slot) return false;
      const b = slot.getBoundingClientRect(), f = figure(name, b.width, b.height);
      const progress = still ? 1 : Math.max(0, Math.min(1, (innerHeight - b.top - b.height * 0.55) / (innerHeight * 0.42)));
      place(f, b.width, b.height, still ? 0 : t, dark, 1 - (1 - progress) ** 2);
      if (fresh) {                                                                              // the first time, they gather from all around
        for (let i = 0; i < COUNT; i++) {
          const a = seed[i] * 40, far = (0.15 + 0.6 * seed[(i * 7 + 3) % COUNT]) * Math.max(b.width, 420) * 0.55;
          x[i] = hold.x[i] = tx[i] + Math.cos(a) * far; y[i] = hold.y[i] = ty[i] + Math.sin(a) * far; hold.r[i] = 0.8;
        }
        fresh = false;
      }
      const reach = f.flat ? REACH * 0.45 : REACH, since = t - changed, away = 60 + b.height * 0.2;
      let busy = false, count = 0;
      for (let i = 0; i < COUNT; i++) {
        const s = seed[i], gone = !f.on[i], late = since < (i / COUNT) * SWEEP_S * 0.7 + s * SWEEP_S * 0.3 && !still;
        let gx = tx[i], gy = ty[i], gr = tr[i];
        if (late) { gx = hold.x[i]; gy = hold.y[i]; gr = hold.r[i]; }
        else if (gone) { gx = hold.x[i] + Math.cos(s * 50) * away; gy = hold.y[i] + Math.sin(s * 50) * away; gr = 0; }
        else {
          const dx = cx + gx - mouse.x, dy = cy + gy - mouse.y, d = Math.hypot(dx, dy);
          if (d < reach && d > 0.1) { const push = ((1 - d / reach) ** 2 * reach * 0.55) / d; gx += dx * push; gy += dy * push; }
        }
        if (still) { x[i] = gx; y[i] = gy; } else {
          const k = 34 + s * 46, ex = gx - x[i], ey = gy - y[i], drift = Math.min(90, Math.abs(ex) + Math.abs(ey)) * 5;
          vx[i] += (ex * k - vx[i] * 1.72 * Math.sqrt(k) + Math.sin(y[i] * 0.013 + s * 5 + t) * drift) * dt;
          vy[i] += (ey * k - vy[i] * 1.72 * Math.sqrt(k) + Math.cos(x[i] * 0.013 + s * 5 + t) * drift) * dt;
          x[i] += vx[i] * dt; y[i] += vy[i] * dt;
        }
        const q = i * 5, colour = colours[f.c[i]], ease = still ? 1 : 1 - Math.exp(-dt * 7);
        look[q] += (gr - look[q]) * ease;
        look[q + 1] += (colour[0] / 255 - look[q + 1]) * ease; look[q + 2] += (colour[1] / 255 - look[q + 2]) * ease; look[q + 3] += (colour[2] / 255 - look[q + 3]) * ease;
        look[q + 4] += ((empty ? 0 : 1) - look[q + 4]) * (still ? 1 : 1 - Math.exp(-dt * 5));
        if (look[q] < 0.12 || look[q + 4] < 0.01) continue;
        const sx = cx + x[i], sy = cy + y[i];
        if (sy < -9 || sy > innerHeight + 9 || sx < -9 || sx > innerWidth + 9) continue;
        const o = count++ * STRIDE;
        out[o] = sx * dpr; out[o + 1] = sy * dpr; out[o + 2] = look[q] * dpr;
        out[o + 3] = look[q + 1]; out[o + 4] = look[q + 2]; out[o + 5] = look[q + 3]; out[o + 6] = look[q + 4];
        busy = true;
      }
      if (gl) {
        gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
        gl.bufferSubData(gl.ARRAY_BUFFER, 0, out.subarray(0, count * STRIDE)); gl.drawArrays(gl.POINTS, 0, count);
      } else if (flat2d) {
        flat2d.clearRect(0, 0, canvas.width, canvas.height);
        for (let i = 0; i < count; i++) {
          const o = i * STRIDE, r = out[o + 2];
          flat2d.fillStyle = `rgb(${out[o + 3] * 255} ${out[o + 4] * 255} ${out[o + 5] * 255} / ${out[o + 6]})`; flat2d.fillRect(out[o] - r, out[o + 1] - r, r * 2, r * 2);
        }
      }
      return busy;
    };

    const loop = (now: number) => {
      frame = 0;
      const busy = draw(now);
      if (reduced.matches) return;
      if (busy || !empty) frame = requestAnimationFrame(loop); else last = 0;                    // nothing on screen: rest until the page moves
    };
    const wake = () => { frame ||= requestAnimationFrame(loop); };
    const onPointer = (e: PointerEvent) => { if (e.pointerType === "mouse") mouse = { x: e.clientX, y: e.clientY }; };
    const onLeave = () => { mouse = { x: -999, y: -999 }; };
    const watch = new MutationObserver(wake), size = new ResizeObserver(wake);
    slots.forEach((el) => { watch.observe(el, { attributeFilter: ["data-figure"] }); size.observe(el); });
    resize();
    addEventListener("resize", resize); addEventListener("scroll", wake, { passive: true });
    addEventListener("pointermove", onPointer, { passive: true }); document.documentElement.addEventListener("pointerleave", onLeave);
    reduced.addEventListener("change", wake);
    return () => {
      cancelAnimationFrame(frame); watch.disconnect(); size.disconnect();
      removeEventListener("resize", resize); removeEventListener("scroll", wake); removeEventListener("pointermove", onPointer);
      document.documentElement.removeEventListener("pointerleave", onLeave); reduced.removeEventListener("change", wake);
    };
  }, [theme]);

  return <canvas ref={ref} aria-hidden="true" className="pointer-events-none fixed inset-0 z-1 size-full" />;
}
