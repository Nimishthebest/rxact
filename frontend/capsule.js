// The capsule picture: coral half holds raw cells, pale half holds a small chart. Used large on the
// landing page, and as the loading animation (add "running"; add "closed" when finished).

const NS = "http://www.w3.org/2000/svg";
const BARS = [110, 96, 79, 65, 55];       // the sample answer: Glucavex share in the five regions, Q2 2026
const GRAINS = [[78, 0], [124, .5], [168, 1.1], [96, 1.5], [146, 1.9], [112, .9], [184, .2], [136, 2.2], [160, 1.7], [88, 2.1]];

function shape(tag, attributes, ...children) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attributes)) node.setAttribute(k, v);
  node.append(...children);
  return node;
}

export function capsule(className = "") {
  const grains = GRAINS.map(([y, delay], i) => {
    const g = shape("rect", { class: "grain", x: 246 + (i % 3) * 8, y, width: 18, height: 12, rx: 3, fill: i % 3 ? "#ffd9cf" : "#ff8a73" });
    g.style.animationDelay = `${-delay}s`;
    if (className.includes("still")) g.setAttribute("transform", `translate(${(i * 47) % 110} 0)`);
    return g;
  });
  return shape("svg", { class: `capsule ${className}`, viewBox: "0 0 640 260", "aria-hidden": "true" },
    shape("ellipse", { class: "half right", cx: 390, cy: 130, rx: 24, ry: 100, fill: "#e2a594" }),
    shape("g", { class: "half left" },
      shape("path", { d: "M250 30H140a100 100 0 0 0 0 200h110z", fill: "#ff8a73" }),
      shape("path", { d: "M42 150a100 100 0 0 0 98 80h110v-52H120c-34 0-62-8-78-28z", fill: "#e96a56" }),
      shape("path", { d: "M92 72c12-12 28-19 48-19h84", fill: "none", stroke: "#ffc7ba", "stroke-width": 11, "stroke-linecap": "round" }),
      shape("ellipse", { cx: 250, cy: 130, rx: 24, ry: 100, fill: "#b5402f" })),
    ...grains,
    shape("g", { class: "half right" },
      shape("path", { d: "M390 30h110a100 100 0 0 1 0 200H390a24 100 0 0 0 0-200z", fill: "#fff1ec" }),
      shape("path", { d: "M390 230h110a100 100 0 0 0 98-80c-16 20-44 28-78 28H409c-4 30-11 52-19 52z", fill: "#f6d3c8" }),
      ...BARS.map((h, i) => {
        const bar = shape("rect", { class: "column", x: 432 + i * 27, y: 188 - h, width: 18, height: h, rx: 3, fill: i ? "#a0124b" : "#ff6f56" });
        bar.style.animationDelay = `${-i * .5}s`;
        return bar;
      })));
}
