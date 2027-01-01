import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ErrorAlert } from "@/components/ErrorAlert";

interface Props {
  open: boolean;
  busy: boolean;
  error: string | null;
  summary: string;
  onConfirm: () => void;
  onClose: () => void;
}

export function CancelDialog({ open, busy, error, summary, onConfirm, onClose }: Props) {
  return (
    <Dialog open={open} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Cancel this booking?</DialogTitle>
          <DialogDescription>{summary}</DialogDescription>
        </DialogHeader>
        {error && <ErrorAlert message={error} />}
        <DialogFooter className="gap-2">
          <Button type="button" variant="outline" className="min-h-11" disabled={busy} onClick={onClose}>
            Keep booking
          </Button>
          <Button type="button" variant="destructive" className="min-h-11" disabled={busy} onClick={onConfirm}>
            {busy ? "Cancelling…" : "Yes, cancel booking"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default CancelDialog;
