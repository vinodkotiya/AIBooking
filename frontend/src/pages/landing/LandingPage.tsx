import { useIsAuthenticated } from "@azure/msal-react";
import { AlertCircle } from "lucide-react";
import { Navigate } from "react-router-dom";
import { AppHeader } from "@/components/AppHeader";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import FeatureList from "./FeatureList";
import Hero from "./Hero";
import { useSignIn } from "./useSignIn";

const STEPS = [
  { title: "Set up", body: "Add your services and the hours you are available." },
  { title: "Share", body: "Send your booking link to customers or put it on your site." },
  { title: "Get booked", body: "Customers pick a slot and you get the booking right away." },
];

export default function LandingPage() {
  const isAuthenticated = useIsAuthenticated();
  const { signIn, error } = useSignIn();

  if (isAuthenticated) return <Navigate to="/admin" replace />;

  return (
    <div className="min-h-screen w-full bg-background text-foreground">
      <AppHeader
        className="px-4 py-3 sm:px-6 lg:px-8"
        title={<span className="text-lg font-bold text-primary">booking.onekarma.ai</span>}
        right={
          <Button type="button" variant="ghost" onClick={signIn} className="min-h-11 min-w-11">
            Sign in
          </Button>
        }
      />
      {error && (
        <div className="mx-auto w-full max-w-5xl px-4 pt-3 sm:px-6 lg:px-8">
          <Alert variant="destructive">
            <AlertCircle />
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        </div>
      )}

      <main>
        <Hero />
        <FeatureList />

        <section aria-labelledby="how-heading" className="bg-muted/50">
          <div className="mx-auto w-full max-w-5xl px-4 py-16 sm:px-6 lg:px-8">
            <h2 id="how-heading" className="text-center text-3xl font-bold text-foreground">
              How it works
            </h2>
            <ol className="mt-10 grid gap-6 sm:grid-cols-3">
              {STEPS.map((s, i) => (
                <li key={s.title}>
                  <Card className="h-full">
                    <CardHeader>
                      <span className="flex size-10 items-center justify-center rounded-full bg-primary font-semibold text-primary-foreground">
                        {i + 1}
                      </span>
                      <CardTitle className="mt-2 text-lg">
                        <h3>{s.title}</h3>
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="text-muted-foreground">{s.body}</CardContent>
                  </Card>
                </li>
              ))}
            </ol>
          </div>
        </section>
      </main>

      <footer className="border-t">
        <div className="mx-auto w-full max-w-5xl px-4 py-8 text-center text-sm text-muted-foreground sm:px-6 lg:px-8">
          OneKarma Booking · booking.onekarma.ai
        </div>
      </footer>
    </div>
  );
}
