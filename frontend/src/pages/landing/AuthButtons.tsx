import { useState } from "react";
import PlaceholderNotice from "./PlaceholderNotice";

type AuthAction = "signup" | "signin" | null;

const MESSAGES = {
  signup: "Sign up is coming soon",
  signin: "Sign in is coming soon",
} as const;

export default function AuthButtons() {
  const [action, setAction] = useState<AuthAction>(null);

  return (
    <div>
      <div className="flex flex-col gap-3 sm:flex-row">
        <button
          type="button"
          onClick={() => setAction("signup")}
          className="min-h-[44px] min-w-[44px] rounded-lg bg-indigo-600 px-6 py-3 text-base font-semibold text-white shadow-sm hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:ring-offset-2"
        >
          Sign up
        </button>
        <button
          type="button"
          onClick={() => setAction("signin")}
          className="min-h-[44px] min-w-[44px] rounded-lg border border-slate-300 bg-white px-6 py-3 text-base font-semibold text-slate-800 hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:ring-offset-2"
        >
          Sign in
        </button>
      </div>
      {action && <PlaceholderNotice message={MESSAGES[action]} />}
    </div>
  );
}
