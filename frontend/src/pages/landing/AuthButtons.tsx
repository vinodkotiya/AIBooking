import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { AlertCircle } from "lucide-react";
import { CTA_CLASS } from "./cta";
import { useSignIn } from "./useSignIn";

export default function AuthButtons() {
  const { signIn, error } = useSignIn();

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-col gap-3 sm:flex-row sm:justify-center">
        <Button type="button" size="lg" onClick={signIn} className={CTA_CLASS}>
          Get started free
        </Button>
        <Button asChild size="lg" variant="outline" className="min-h-12 min-w-11 px-6 text-base">
          <a href="#ai-booking">See how AI booking works</a>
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
