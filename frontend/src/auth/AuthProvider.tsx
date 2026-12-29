import { useEffect, useState, type ReactNode } from "react";
import { MsalProvider } from "@azure/msal-react";
import { setAuthHandlers } from "../api/client";
import { acquireToken, startLogin } from "./useAuthToken";
import { msalInstance } from "./msalConfig";

/** Initializes MSAL, then wires the API client to it. */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let cancelled = false;
    msalInstance
      .initialize()
      .then(() => msalInstance.handleRedirectPromise())
      .then((result) => {
        if (result?.account) msalInstance.setActiveAccount(result.account);
        else if (!msalInstance.getActiveAccount()) {
          const [first] = msalInstance.getAllAccounts();
          if (first) msalInstance.setActiveAccount(first);
        }
      })
      .catch(() => undefined)
      .finally(() => {
        if (!cancelled) {
          setAuthHandlers({ getToken: () => acquireToken(msalInstance), onUnauthorized: () => startLogin(msalInstance) });
          setReady(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (!ready) return null;
  return <MsalProvider instance={msalInstance}>{children}</MsalProvider>;
}
