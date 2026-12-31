import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface Props {
  message: string;
  onRetry?: () => void;
  /** Label of the retry button. Defaults to "Try again". */
  retryLabel?: string;
  className?: string;
}

export function ErrorAlert({ message, onRetry, retryLabel = "Try again", className }: Props) {
  return (
    <Alert variant="destructive" role="alert" className={cn(className)}>
      <AlertDescription>
        <p>{message}</p>
        {onRetry && (
          <Button type="button" variant="outline" size="sm" className="min-h-11" onClick={onRetry}>
            {retryLabel}
          </Button>
        )}
      </AlertDescription>
    </Alert>
  );
}
