// What the dots can form. Solid figures are points spread evenly over real surfaces, about 1 unit in radius, with the
// direction each point faces. Flat ones are laid out in pixels for the box they stand in.
export const COUNT = 7495;                 // 1,155 + 6,340: enough to draw a share as one number over the other
const BERRY = 0, CORAL = 1, QUIET = 2;

export interface Figure {
  flat: boolean;
  p: Float32Array;                         // x, y, z per dot
  n: Float32Array;                         // the way it faces (solid figures)
  c: Uint8Array;                           // colour
  on: Uint8Array;                          // 0: this dot isn't needed here
  gap: number;                             // space between neighbours, in units (solid) or pixels (flat)
  pose: { lean: number; pitch: number; yaw: number; swing: number; spin: number; roll: number; fit: number };
}
type V = [number, number, number];
interface Surface { area: number; c: number; at: (u: number, v: number) => [V, V] }

const TAU = Math.PI * 2;
const add = (a: V, b: V, k = 1): V => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k];
const cross = (a: V, b: V): V => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a: V): V => { const l = Math.hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

const tube = (a: V, b: V, r: number, c: number): Surface => {
  const d = add(b, a, -1), axis = unit(d), side = unit(cross(axis, Math.abs(axis[1]) > 0.9 ? [1, 0, 0] : [0, 1, 0])), up = cross(axis, side);
  return { area: TAU * r * Math.hypot(...d), c, at: (u, v) => {
    const n = add(add([0, 0, 0], side, Math.cos(v * TAU)), up, Math.sin(v * TAU));
    return [add(add(a, d, u), n, r), n];
  } };
};
/** A ball, or the part of one that faces `axis` (from = 0: half of it). */
const ball = (at: V, r: number, c: number, axis: V = [1, 0, 0], from = -1): Surface => {
  const side = unit(cross(axis, Math.abs(axis[1]) > 0.9 ? [1, 0, 0] : [0, 1, 0])), up = cross(axis, side);
  return { area: TAU * r * r * (1 - from), c, at: (u, v) => {
    const h = from + (1 - from) * u, w = Math.sqrt(1 - h * h);
    const n = add(add(add([0, 0, 0], axis, h), side, w * Math.cos(v * TAU)), up, w * Math.sin(v * TAU));
    return [add(at, n, r), n];
  } };
};
const disc = (at: V, r: number, axis: V, c: number): Surface => {
  const side = unit(cross(axis, Math.abs(axis[1]) > 0.9 ? [1, 0, 0] : [0, 1, 0])), up = cross(axis, side);
  return { area: Math.PI * r * r, c, at: (u, v) => [add(add(at, side, r * Math.sqrt(u) * Math.cos(v * TAU)), up, r * Math.sqrt(u) * Math.sin(v * TAU)), axis] };
};

const blank = (flat: boolean): Figure => ({
  flat, p: new Float32Array(COUNT * 3), n: new Float32Array(COUNT * 3), c: new Uint8Array(COUNT), on: new Uint8Array(COUNT), gap: 1,
  pose: { lean: 0, pitch: 0, yaw: 0, swing: 0, spin: 0, roll: 0, fit: 1 },
});

function solid(surfaces: Surface[], pose: Partial<Figure["pose"]>): Figure {
  const area = surfaces.reduce((sum, s) => sum + s.area, 0), dots: [V, V, number][] = [];
  surfaces.forEach((s, k) => {
    const many = k === surfaces.length - 1 ? COUNT - dots.length : Math.round((COUNT * s.area) / area);
    // the R2 sequence covers a surface evenly without falling into rows
    for (let i = 0; i < many && dots.length < COUNT; i++) dots.push([...s.at((0.5 + i * 0.7548776662) % 1, (0.5 + i * 0.5698402910) % 1), s.c]);
  });
  dots.sort((a, b) => a[0][0] - b[0][0]);        // left to right in every figure, so dots travel together
  const f = blank(false);
  dots.forEach(([p, n, c], i) => { f.p.set(p, i * 3); f.n.set(n, i * 3); f.c[i] = c; f.on[i] = 1; });
  f.gap = Math.sqrt(area / COUNT);
  Object.assign(f.pose, pose);
  return f;
}

const capsule = (pose: Partial<Figure["pose"]>) => solid([
  tube([-0.55, 0, 0], [0.04, 0, 0], 0.41, BERRY), ball([-0.55, 0, 0], 0.41, BERRY, [-1, 0, 0], 0),
  tube([0.085, 0, 0], [0.57, 0, 0], 0.38, CORAL), ball([0.57, 0, 0], 0.38, CORAL, [1, 0, 0], 0),
], pose);

/** Aspirin, C9H8O4 without its hydrogens: carbon in berry, oxygen in coral. */
function aspirin() {
  const s = Math.sqrt(3) / 2;
  const atoms: [number, number, number, number][] = [
    [0, 1, 0, 0], [s, 0.5, 0, 0], [s, -0.5, 0, 0], [0, -1, 0, 0], [-s, -0.5, 0, 0], [-s, 0.5, 0, 0],
    [2 * s, 1, 0.1, 0], [2 * s, 2, 0.25, 1], [3 * s, 0.5, -0.05, 1],
    [2 * s, -1, 0.25, 1], [3 * s, -1.5, 0.45, 0], [4 * s, -1, 0.6, 1], [3 * s, -2.5, 0.45, 0]];
  const bonds = [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [5, 0], [1, 6], [6, 7], [6, 8], [2, 9], [9, 10], [10, 11], [10, 12]];
  const k = 0.375, at = atoms.map(([x, y, z]): V => [(x - 1.25) * k, (y + 0.25) * k, (z - 0.15) * k]);
  return solid([
    ...bonds.map(([a, b]) => { const d = unit(add(at[b], at[a], -1)); return tube(add(at[a], d, 0.135), add(at[b], d, -0.135), 0.036, QUIET); }),
    ...atoms.map(([, , , o], i) => ball(at[i], o ? 0.145 : 0.13, o ? CORAL : BERRY)),
  ], { pitch: 0.25, swing: 0.5, lean: 0.1, fit: 0.86 });
}

function blister() {
  const W = 0.92, H = 0.56, R = 0.155, wells: V[] = [];
  for (const y of [-0.27, 0.27]) for (const x of [-0.66, -0.22, 0.22, 0.66]) wells.push([x, y, 0.03]);
  const sheet: Surface = { area: 4 * W * H * 0.8, c: QUIET, at: (u, v) => {
    let x = (2 * u - 1) * W, y = (2 * v - 1) * H;
    for (const [a, b] of wells) {                 // a dot that falls in a well moves to its rim
      const d = Math.hypot(x - a, y - b);
      if (d < R) { x = a + ((x - a) / (d || 1)) * R; y = b + ((y - b) / (d || 1)) * R; }
    }
    return [[x, y, 0], [0, 0, 1]];
  } };
  return solid([sheet, ...wells.flatMap((w, i) => [tube(w, [w[0], w[1], 0.13], R, i % 2 ? BERRY : CORAL), ball([w[0], w[1], 0.06], R * 1.02, i % 2 ? BERRY : CORAL, [0, 0, 1], 0.2)])],
    { pitch: -0.62, lean: 0.36, swing: 0.3, yaw: -0.1, fit: 1.02 });
}

function dna() {
  const turns = 1.6, r = 0.33, at = (u: number, side: number): V => [2 * u - 1, r * Math.cos(u * turns * TAU + side), r * Math.sin(u * turns * TAU + side)];
  const strand = (side: number, c: number): Surface => ({ area: TAU * 0.062 * 2 * Math.hypot(1, Math.PI * turns * r), c, at: (u, v) => {
    const axis = unit(add(at(u + 0.001, side), at(u - 0.001, side), -1)), out = unit([0, Math.cos(u * turns * TAU + side), Math.sin(u * turns * TAU + side)]), up = cross(axis, out);
    const n = unit(add(add([0, 0, 0], out, Math.cos(v * TAU)), up, Math.sin(v * TAU)));
    return [add(at(u, side), n, 0.062), n];
  } });
  const rungs = Array.from({ length: 15 }, (_, i) => (i + 0.5) / 15).flatMap((u) => [tube(at(u, 0), [2 * u - 1, 0, 0], 0.028, BERRY), tube([2 * u - 1, 0, 0], at(u, Math.PI), 0.028, CORAL)]);
  return solid([strand(0, BERRY), strand(Math.PI, CORAL), ...rungs], { lean: 0.62, yaw: 0.25, spin: 0.55, fit: 1.1 });
}

function bottle() {
  const ridged = tube([0, 0.5, 0], [0, 0.84, 0], 0.47, BERRY);
  const cap: Surface = { ...ridged, at: (u, v) => {
    const [p, n] = ridged.at(u, v), wave = Math.sin(v * TAU * 26) * 0.55;       // grip ridges, by tilting the surface
    return [p, unit([n[0] - n[2] * wave, 0, n[2] + n[0] * wave])];
  } };
  return solid([
    tube([0, -0.8, 0], [0, -0.52, 0], 0.46, CORAL), tube([0, -0.5, 0], [0, 0.08, 0], 0.475, QUIET), tube([0, 0.1, 0], [0, 0.32, 0], 0.46, CORAL),
    { area: 0.42, c: CORAL, at: (u, v) => { const r = 0.46 - 0.1 * u; return [[r * Math.cos(v * TAU), 0.32 + 0.12 * u, r * Math.sin(v * TAU)], unit([Math.cos(v * TAU), 0.8, Math.sin(v * TAU)])]; } },
    cap, disc([0, 0.84, 0], 0.47, [0, 1, 0], BERRY),
  ], { lean: -0.3, pitch: 0.4, spin: 0.35, fit: 1 });
}

/* ---- real prescriptions: diabetes sample data, 1 April to 30 June 2026, one dot each ---------------------------- */

export const MARKET = 6340, BRAND = 1155;
// [our brand, all] for each way to define the market
export const SHARES = [[BRAND, MARKET], [BRAND, 3103], [237, 476]] as const;
export const REGIONS = [["Northeast", 259, 1026], ["Midwest", 310, 1417], ["Southeast", 225, 1248], ["South Central", 188, 1267], ["West", 173, 1382]] as const;
export const REGION_BOX = { left: 0.24, right: 0.17, row: 0.62 };             // parts of the box: room for names, for shares, a row's fill
export const FRACTION_BOX = { height: 0.3, top: 0.12, bottom: 0.6 };

/** `count` places on an even grid inside a pill, left to right. */
function pill(count: number, x: number, y: number, w: number, h: number): { at: [number, number][]; gap: number } {
  const r = Math.min(w, h) / 2;
  const cells = (gap: number) => {
    const out: [number, number][] = [], columns = Math.floor((w - gap * 0.4) / gap), rows = Math.floor((h - gap * 0.4) / gap);
    for (let i = 0; i < columns; i++) for (let j = 0; j < rows; j++) {
      const px = (i - (columns - 1) / 2) * gap, py = (j - (rows - 1) / 2) * gap, over = Math.max(0, Math.abs(px) - (w / 2 - r)), up = Math.max(0, Math.abs(py) - (h / 2 - r));
      if (Math.hypot(over, up) <= r - gap * 0.3) out.push([x + px, y + py]);
    }
    return out;
  };
  let lo = 0.5, hi = Math.sqrt((w * h) / count) * 1.3;
  for (let i = 0; i < 24; i++) { const mid = (lo + hi) / 2; if (cells(mid).length >= count) lo = mid; else hi = mid; }
  const all = cells(lo), spare = all.length - count;
  // places left over come off the two round ends, so the inside has no holes
  const rim = ([px, py]: [number, number]) => { const over = Math.abs(px - x) - (w / 2 - r); return over > 0 ? Math.hypot(over, py - y) : -1; };
  const cut = spare ? new Set([...all].sort((a, b) => rim(b) - rim(a)).slice(0, spare)) : null;
  return { at: cut ? all.filter((p) => !cut.has(p)) : all, gap: lo };
}

/** Dots 0-1154 are our brand's (0-236 for new patients), then its class to 3102 (1155-1262 new), then the rest (3103-3233 new). */
function share(which: number, w: number, h: number): Figure {
  const f = blank(true), [ours, all] = SHARES[which], { at, gap } = pill(all, 0, 0, w, h);
  const ids = which < 2 ? Array.from({ length: all }, (_, i) => i) : [...range(0, 237), ...range(BRAND, 1263), ...range(3103, 3234)];
  // shuffled inside its colour, so the dots that leave come from everywhere
  const mix = (from: number, many: number, i: number) => from + ((i * 7919) % many);
  ids.forEach((id, i) => {
    const [x, y] = at[i < ours ? mix(0, ours, i) : mix(ours, all - ours, i - ours)] ?? at[i];
    f.p.set([x, y, 0], id * 3); f.on[id] = 1; f.c[id] = i < ours ? CORAL : QUIET;
  });
  f.gap = gap;
  return f;
}
const range = (from: number, to: number) => Array.from({ length: to - from }, (_, i) => from + i);

/** Spreadsheets as they come: tilted, overlapping, rows of short entries under a header. */
function files(w: number, h: number): Figure {
  const f = blank(true), k = Math.min(w / 640, h / 460);
  const sheets = [[-0.23, -0.2, -0.12, 9], [0.24, -0.24, 0.09, 7], [-0.22, 0.25, 0.07, 6], [0.22, 0.22, -0.08, 8]] as const;
  let id = 0;
  const each = Math.floor(COUNT / sheets.length), gap = 5.1 * k;
  sheets.forEach(([sx, sy, turn, columns], s) => {
    const across = 58, cos = Math.cos(turn), sin = Math.sin(turn);
    for (let i = 0, seen = 0; seen < each && i < each * 3; i++) {
      const column = i % across, row = Math.floor(i / across), cell = Math.floor((column / across) * columns), inside = (column / across) * columns - cell;
      if (row >= 40 || row % 3 === 2 || inside > 0.45 + ((cell * 37 + (row > 1 ? Math.floor(row / 3) * 53 : 0) + s * 11) % 40) / 100) continue;
      const x = (column - across / 2) * gap, y = (row - 20) * gap;
      f.p.set([sx * w + x * cos - y * sin, sy * h + x * sin + y * cos, 0], id * 3);
      f.c[id] = row < 2 ? BERRY : (cell === 2 + (s % 3) ? CORAL : QUIET); f.on[id] = 1; id++; seen++;
    }
  });
  f.gap = gap;
  return f;
}

/** The definition as a picture: our brand's prescriptions over all of them, at one scale. */
function fraction(w: number, h: number): Figure {
  const f = blank(true), tall = h * FRACTION_BOX.height, { at, gap } = pill(MARKET, 0, (FRACTION_BOX.bottom + FRACTION_BOX.height / 2 - 0.5) * h, w * 0.98, tall);
  const top = pill(BRAND, -w * 0.49 + (w * 0.98 * BRAND) / MARKET / 2 + 2, (FRACTION_BOX.top + FRACTION_BOX.height / 2 - 0.5) * h, Math.max(tall * 0.62, (w * 0.98 * BRAND) / MARKET), tall);
  top.at.forEach(([x, y], i) => { f.p.set([x, y, 0], i * 3); f.c[i] = CORAL; f.on[i] = 1; });
  at.forEach(([x, y], i) => { const id = BRAND + i; f.p.set([x, y, 0], id * 3); f.c[id] = i < BRAND ? CORAL : BERRY; f.on[id] = 1; });
  f.gap = Math.min(gap, top.gap);
  return f;
}

/** The answer: each region's prescriptions in a row, our brand's first. */
function regions(w: number, h: number): Figure {
  const f = blank(true), { left, right, row } = REGION_BOX, wide = w * (1 - left - right), tall = (h / REGIONS.length) * row;
  let ours = 0, others = BRAND, gap = 99;
  REGIONS.forEach(([, brand, all], r) => {
    const places = pill(all, w * (left - 0.5) + wide / 2, h * ((r + 0.5) / REGIONS.length - 0.5), wide, tall);
    gap = Math.min(gap, places.gap);
    places.at.forEach(([x, y], i) => { const id = i < brand ? ours++ : others++; f.p.set([x, y, 0], id * 3); f.c[id] = i < brand ? CORAL : QUIET; f.on[id] = 1; });
  });
  f.gap = gap;
  return f;
}

const SOLID: Record<string, () => Figure> = {
  capsule: () => capsule({ lean: 0.62, swing: 0.34, roll: 0, fit: 1.12 }),
  closing: () => capsule({ lean: 0.1, swing: 0.2, fit: 1.95 }),
  aspirin, blister, dna, bottle,
};
const FLAT: Record<string, (w: number, h: number) => Figure> = {
  "share-0": (w, h) => share(0, w, h), "share-1": (w, h) => share(1, w, h), "share-2": (w, h) => share(2, w, h), files, fraction, regions,
};

const made = new Map<string, Figure>();
export function figure(name: string, w: number, h: number): Figure {
  const key = name in SOLID ? name : `${name} ${Math.round(w)} ${Math.round(h)}`;
  let f = made.get(key);
  if (!f) {
    if (made.size > 40) made.clear();
    made.set(key, f = name in SOLID ? SOLID[name]() : FLAT[name](w, h));
  }
  return f;
}
