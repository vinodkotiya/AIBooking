import { Sparkles } from "lucide-react";
import AuthButtons from "./AuthButtons";

export default function Hero() {
  return (
    <section className="bg-gradient-to-b from-teal-500/10 to-background">
      <div className="mx-auto w-full max-w-5xl px-4 py-16 text-center sm:px-6 sm:py-24 lg:px-8">
        <p className="mx-auto inline-flex items-center gap-1.5 rounded-full border border-teal-600/30 bg-teal-500/10 px-3 py-1 text-sm font-medium text-teal-800 dark:text-teal-300">
          <Sparkles className="size-4" aria-hidden="true" />
          AI-powered booking that works while you sleep
        </p>
        <h1 className="mt-5 text-4xl font-extrabold tracking-tight text-foreground sm:text-5xl lg:text-6xl">
          AI Booking for Local Businesses{" "}
          <span className="bg-gradient-to-r from-teal-700 to-teal-400 bg-clip-text text-transparent">
            — Free
          </span>
        </h1>
        <p className="mx-auto mt-6 max-w-2xl text-lg text-muted-foreground">
          Share one link. Customers book in seconds.
          <br />
          Your AI assistant can also take bookings over chat, even when you are busy.
        </p>
        <div className="mx-auto mt-8 flex max-w-xl flex-col items-stretch sm:items-center">
          <AuthButtons />
          <p className="mt-4 text-sm font-medium text-foreground">
            Free for early businesses · No credit card · Ready in minutes
          </p>
        </div>
      </div>
    </section>
  );
}
