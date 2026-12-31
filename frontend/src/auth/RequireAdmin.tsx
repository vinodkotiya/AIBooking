import { useEffect, type ReactNode } from "react";
import { useIsAuthenticated, useMsal } from "@azure/msal-react";
import { InteractionStatus } from "@azure/msal-browser";
import { LoadingState } from "@/components/LoadingState";
import { startLogin } from "./useAuthToken";

/** Route guard: renders children when signed in, otherwise triggers Entra login. */
export function RequireAdmin({ children }: { children: ReactNode }) {
  const { instance, inProgress } = useMsal();
  const isAuthenticated = useIsAuthenticated();

  useEffect(() => {
    if (!isAuthenticated && inProgress === InteractionStatus.None) {
      void startLogin(instance);
    }
  }, [isAuthenticated, inProgress, instance]);

  if (!isAuthenticated) return <LoadingState label="Signing in…" className="p-4" />;
  return <>{children}</>;
}
