import type { Step } from "@/pages/public/lib/flow";
import { cn } from "@/lib/utils";

interface Props {
  current: Step;
  steps: Step[];
  className?: string;
}

export function StepIndicator({ current, steps, className }: Props) {
  const index = steps.indexOf(current);
  if (index < 0) return null;
  return (
    <div className={cn("flex items-center justify-between gap-2", className)}>
      <p className="text-sm text-muted-foreground">
        Step {index + 1} of {steps.length}
      </p>
      <ol className="flex items-center gap-1.5">
        {steps.map((s, i) => (
          <li
            key={s}
            aria-current={s === current ? "step" : undefined}
            className={cn("h-2 w-2 rounded-full", i <= index ? "bg-primary" : "bg-muted")}
          >
            <span className="sr-only">{s}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}
