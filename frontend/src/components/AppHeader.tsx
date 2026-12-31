import type { ReactNode } from "react";
import { ModeToggle } from "@/theme";
import { cn } from "@/lib/utils";

interface Props {
  /** Brand or title content shown at the start of the header. */
  title?: ReactNode;
  /** Extra content shown before the mode toggle. */
  right?: ReactNode;
  className?: string;
}

export function AppHeader({ title, right, className }: Props) {
  return (
    <header className={cn("flex items-center justify-between gap-2 border-b bg-background p-2", className)}>
      <div className="min-w-0 flex-1">{title}</div>
      <div className="flex items-center gap-2">
        {right}
        <ModeToggle />
      </div>
    </header>
  );
}
