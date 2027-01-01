import { useIsAuthenticated } from "@azure/msal-react";
import { AlertCircle } from "lucide-react";
import { Navigate } from "react-router-dom";
import { AppHeader } from "@/components/AppHeader";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import AiHighlight from "./AiHighlight";
import { CTA_CLASS } from "./cta";
import FeatureList from "./FeatureList";
import Hero from "./Hero";
import { useSignIn } from "./useSignIn";

const STEPS = [
  { title: "Set up", body: "Add your services, duration, buffer time and availability." },
  { title: "Share", body: "Send your personal booking link or put it on your website or Instagram." },
  { title: "Get booked", body: "Customers book themselves or via AI chat." },
  { title: "Manage", body: "Cancel or reschedule with one click. No login needed for customers." },
];

const AUDIENCE = [
  "Hair salons & barbers",
  "Wellness & massage therapists",
  "Coaches & consultants",
  "Clinics & practitioners",
  "Tutors & local service businesses",
];

export default function LandingPage() {
  const isAuthenticated = useIsAuthenticated();
  const { signIn, error } = useSignIn();

  if (isAuthenticated) return <Navigate to="/admin" replace />;

  return (
    <div className="min-h-screen w-full bg-background text-foreground">
      <AppHeader
        className="px-4 py-3 sm:px-6 lg:px-8"
        title={<span className="text-lg font-bold text-teal-800 dark:text-teal-300">OneKarma Booking</span>}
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

        <section aria-label="Who it is built for" className="border-y bg-teal-500/5">
          <p className="mx-auto w-full max-w-5xl px-4 py-4 text-center text-sm font-medium text-foreground sm:px-6 lg:px-8">
            Built for salons, wellness studios, coaches, clinics & local service businesses in North
            Vancouver and beyond.
          </p>
        </section>

        <FeatureList />
        <AiHighlight onEnable={signIn} />

        <section aria-labelledby="how-heading" className="bg-muted/50">
          <div className="mx-auto w-full max-w-5xl px-4 py-16 sm:px-6 lg:px-8">
            <h2 id="how-heading" className="text-center text-3xl font-extrabold text-foreground sm:text-4xl">
              How it works
            </h2>
            <ol className="mt-10 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
              {STEPS.map((s, i) => (
                <li key={s.title}>
                  <Card className="h-full">
                    <CardHeader>
                      <span className="flex size-10 items-center justify-center rounded-full bg-teal-700 font-semibold text-white">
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

        <section aria-labelledby="who-heading" className="bg-background">
          <div className="mx-auto w-full max-w-5xl px-4 py-16 sm:px-6 lg:px-8">
            <h2 id="who-heading" className="text-center text-3xl font-extrabold text-foreground sm:text-4xl">
              Who it is perfect for
            </h2>
            <ul className="mt-8 flex flex-wrap justify-center gap-3">
              {AUDIENCE.map((a) => (
                <li key={a} className="rounded-full border border-teal-600/30 bg-teal-500/10 px-4 py-2 text-sm font-medium">
                  {a}
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section aria-labelledby="final-heading" className="bg-gradient-to-b from-background to-teal-500/15">
          <div className="mx-auto w-full max-w-3xl px-4 py-16 text-center sm:px-6 lg:px-8">
            <h2 id="final-heading" className="text-3xl font-extrabold text-foreground sm:text-4xl">
              Start taking better bookings today, free
            </h2>
            <p className="mt-4 text-muted-foreground">
              No monthly fees for early businesses. Set up in minutes. Look professional. Let AI help
              you get more bookings.
            </p>
            <Button type="button" size="lg" onClick={signIn} className={`${CTA_CLASS} mt-8`}>
              Create your free booking page
            </Button>
          </div>
        </section>
      </main>

      <footer className="border-t">
        <div className="mx-auto w-full max-w-5xl px-4 py-8 text-center text-sm text-muted-foreground sm:px-6 lg:px-8">
          OneKarma Booking · booking.onekarma.ai · AI-powered booking that works while you sleep
        </div>
      </footer>
    </div>
  );
}
