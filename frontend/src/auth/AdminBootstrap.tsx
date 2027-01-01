import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useMsal } from "@azure/msal-react";
import { apiRequest } from "../api/client";
import { Button } from "@/components/ui/button";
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
  logo_url?: string | null;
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
  const { instance } = useMsal();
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
        setState({ phase: "error", message: "Your session could not be loaded. Please sign in again." });
      }
    })();
  }, [attempt]);

  if (state.phase === "loading") {
    return <LoadingState label="Loading your account" className="p-8" />;
  }
  if (state.phase === "error") {
    return (
      <div className="space-y-3 p-4">
        <ErrorAlert message={state.message} />
        <div className="flex gap-2">
          <Button
            type="button"
            className="min-h-11"
            onClick={() =>
              void instance.logoutRedirect({ postLogoutRedirectUri: window.location.origin + "/" })
            }
          >
            Sign out
          </Button>
          <Button type="button" variant="outline" className="min-h-11" onClick={() => setAttempt((n) => n + 1)}>
            Retry
          </Button>
        </div>
      </div>
    );
  }
  return <MeProvider me={state.me}>{children}</MeProvider>;
}
