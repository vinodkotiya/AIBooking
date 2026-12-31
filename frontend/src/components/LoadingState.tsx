import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

interface Props {
  label?: string;
  className?: string;
}

export function LoadingState({ label = "Loading…", className }: Props) {
  return (
    <div role="status" className={cn("flex flex-col gap-2", className)}>
      <Skeleton className="h-4 w-1/2" />
      <Skeleton className="h-4 w-full" />
      <Skeleton className="h-4 w-3/4" />
      <span className="text-sm text-muted-foreground">{label}</span>
    </div>
  );
}
