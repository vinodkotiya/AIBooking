import { useIsAuthenticated } from "@azure/msal-react";
import { Navigate } from "react-router-dom";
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
    <div className="min-h-screen w-full bg-white text-slate-900">
      <header className="border-b border-slate-200">
        <nav className="mx-auto flex w-full max-w-5xl items-center justify-between px-4 py-3 sm:px-6 lg:px-8">
          <span className="text-lg font-bold text-indigo-600">booking.onekarma.ai</span>
          <button
            type="button"
            onClick={signIn}
            className="min-h-[44px] min-w-[44px] rounded-lg px-4 text-sm font-semibold text-slate-800 hover:bg-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
          >
            Sign in
          </button>
        </nav>
        {error && (
          <div className="mx-auto w-full max-w-5xl px-4 pb-3 sm:px-6 lg:px-8">
            <p role="alert" className="text-sm text-red-600">
              {error}
            </p>
          </div>
        )}
      </header>

      <main>
        <Hero />
        <FeatureList />

        <section aria-labelledby="how-heading" className="bg-slate-50">
          <div className="mx-auto w-full max-w-5xl px-4 py-16 sm:px-6 lg:px-8">
            <h2 id="how-heading" className="text-center text-3xl font-bold text-slate-900">
              How it works
            </h2>
            <ol className="mt-10 grid gap-6 sm:grid-cols-3">
              {STEPS.map((s, i) => (
                <li key={s.title} className="rounded-xl bg-white p-6 shadow-sm">
                  <span className="flex h-10 w-10 items-center justify-center rounded-full bg-indigo-600 font-semibold text-white">
                    {i + 1}
                  </span>
                  <h3 className="mt-4 text-lg font-semibold">{s.title}</h3>
                  <p className="mt-2 text-slate-600">{s.body}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-200">
        <div className="mx-auto w-full max-w-5xl px-4 py-8 text-center text-sm text-slate-500 sm:px-6 lg:px-8">
          OneKarma Booking · booking.onekarma.ai
        </div>
      </footer>
    </div>
  );
}
