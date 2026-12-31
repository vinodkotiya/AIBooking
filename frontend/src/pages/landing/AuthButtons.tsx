import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { AlertCircle } from "lucide-react";
import { useSignIn } from "./useSignIn";

export default function AuthButtons() {
  const { signIn, error } = useSignIn();

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-col gap-3 sm:flex-row sm:justify-center">
        <Button type="button" size="lg" onClick={signIn} className="min-h-11 min-w-11">
          Get started
        </Button>
        <Button type="button" size="lg" variant="outline" onClick={signIn} className="min-h-11 min-w-11">
          Sign in
        </Button>
      </div>
      {error && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
    </div>
  );
}
