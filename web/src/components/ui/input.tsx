import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

const shared = "type-ui w-full rounded-md border border-input bg-background px-3 py-2 font-normal placeholder:text-muted-foreground";

export const Input = ({ className, ...props }: ComponentProps<"input">) => <input className={cn(shared, "h-10", className)} {...props} />;
export const Textarea = ({ className, ...props }: ComponentProps<"textarea">) => <textarea className={cn(shared, "block resize-y", className)} {...props} />;
