import * as React from "react";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { cn } from "@/lib/utils";

interface DescriptionDisclosureProps {
  text: string | null | undefined;
  className?: string;
}

/** Collapsed-by-default description with a More/Less toggle. Renders nothing for empty text. */
export function DescriptionDisclosure({ text, className }: DescriptionDisclosureProps) {
  const [open, setOpen] = React.useState(false);
  if (!text || !text.trim()) return null;

  return (
    <Collapsible open={open} onOpenChange={setOpen} className={cn("text-sm", className)}>
      <CollapsibleTrigger
        type="button"
        onClick={(e) => e.stopPropagation()}
        className="inline-flex min-h-11 min-w-11 items-center rounded-md px-2 text-sm font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        {open ? "Less" : "More"}
      </CollapsibleTrigger>
      <CollapsibleContent className="whitespace-pre-line px-2 pb-2 text-muted-foreground">
        {text}
      </CollapsibleContent>
    </Collapsible>
  );
}
