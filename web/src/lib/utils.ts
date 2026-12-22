import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

// The type-* styles in index.css: the last one given wins, as with any other class.
const twMerge = extendTailwindMerge<"type">({
  extend: { classGroups: { type: [{ type: ["display", "title", "heading", "subheading", "lead", "body", "ui", "small", "figure", "sql"] }] } },
});

export const cn = (...inputs: ClassValue[]) => twMerge(clsx(inputs));
