import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { apiRequest } from "../api/client";
import type { TenantTheme } from "@/theme";
import { LoadingState } from "@/components/LoadingState";
import { ErrorAlert } from "@/components/ErrorAlert";

export interface MeUser {
  id: string;
  email: string;
  name?: string | null;
  role: string;
}
export interface MeTenant {
  id: string;
  name: string;
  tenant_slug: string;
  provider_label?: string | null;
  timezone: string;
  theme: TenantTheme;
}
export interface Me {
  email: string;
  name?: string | null;
  user: MeUser | null;
  tenant: MeTenant | null;
}

const MeContext = createContext<Me | null>(null);

export function MeProvider({ me, children }: { me: Me; children: ReactNode }) {
  return <MeContext.Provider value={me}>{children}</MeContext.Provider>;
}

/** Returns the signed-in user's profile, or null outside an AdminBootstrap. */
export function useMe(): Me | null {
  return useContext(MeContext);
}

type State =
  | { phase: "loading" }
  | { phase: "ready"; me: Me }
  | { phase: "error"; message: string };

export function AdminBootstrap({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);
  const startedFor = useRef<number | null>(null);

  useEffect(() => {
    // Guard against StrictMode's double effect invocation for the same attempt.
    if (startedFor.current === attempt) return;
    startedFor.current = attempt;
    setState({ phase: "loading" });
    (async () => {
      try {
        let me = await apiRequest<Me>("/me");
        if (me.tenant === null) {
          const created = await apiRequest<Pick<Me, "user" | "tenant">>("/onboarding", {
            method: "POST",
            body: { timezone: Intl.DateTimeFormat().resolvedOptions().timeZone },
          });
          me = { ...me, user: created.user, tenant: created.tenant };
        }
        setState({ phase: "ready", me });
      } catch {
        setState({ phase: "error", message: "We could not set up your account. Please try again." });
      }
    })();
  }, [attempt]);

  if (state.phase === "loading") {
    return <LoadingState label="Loading your account" className="p-8" />;
  }
  if (state.phase === "error") {
    return (
      <div className="p-4">
        <ErrorAlert message={state.message} retryLabel="Retry" onRetry={() => setAttempt((n) => n + 1)} />
      </div>
    );
  }
  return <MeProvider me={state.me}>{children}</MeProvider>;
}
