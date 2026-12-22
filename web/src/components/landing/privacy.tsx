import { Cloud, Laptop } from "lucide-react";

// What leaves the computer: src/pharmasql/uploads.py and llm/*. Keep this list true when a prompt changes.
const SIDES = [
  { Icon: Laptop, title: "Stays on your computer", items: ["Your Excel and CSV files", "The database they are loaded into", "Every calculation", "Your chat, until you close the tab"] },
  { Icon: Cloud, title: "Goes to Claude", items: ["Your questions, and any notes you add", "Table and column names, with common values", "Your metric definitions", "The result of each query, to write the answer"] },
];

export function Privacy() {
  return (
    <div className="mt-12 grid gap-x-16 gap-y-12 md:grid-cols-2">
      {SIDES.map(({ Icon, title, items }) => (
        <section key={title}>
          <h3 className="type-heading flex items-center gap-3"><Icon className="size-6 shrink-0 text-berry dark:text-primary" aria-hidden="true" />{title}</h3>
          <ul className="type-lead mt-5 divide-y border-y">{items.map((x) => <li key={x} className="py-3.5">{x}</li>)}</ul>
        </section>
      ))}
    </div>
  );
}
