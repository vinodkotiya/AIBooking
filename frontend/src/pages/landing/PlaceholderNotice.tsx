import { Info } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";

export interface PlaceholderNoticeProps {
  message: string;
}

export default function PlaceholderNotice({ message }: PlaceholderNoticeProps) {
  return (
    <Alert role="status" className="mt-4">
      <Info />
      <AlertDescription>{message}</AlertDescription>
    </Alert>
  );
}
