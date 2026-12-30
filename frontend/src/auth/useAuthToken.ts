import {
  InteractionRequiredAuthError,
  type IPublicClientApplication,
} from "@azure/msal-browser";
import { useMsal } from "@azure/msal-react";
import { useCallback } from "react";
import { loginRequest } from "./msalConfig";

/** Returns an access token via acquireTokenSilent, or null when sign-in is required (login is then started). */
export async function acquireToken(app: IPublicClientApplication, forceRefresh = false): Promise<string | null> {
  const account = app.getActiveAccount() ?? app.getAllAccounts()[0];
  if (!account) {
    await startLogin(app);
    return null;
  }
  try {
    const res = await app.acquireTokenSilent({ ...loginRequest, account, forceRefresh });
    return res.accessToken;
  } catch (e) {
    if (e instanceof InteractionRequiredAuthError) {
      await startLogin(app);
      return null;
    }
    throw e;
  }
}

export function startLogin(app: IPublicClientApplication): Promise<void> {
  return app.loginRedirect({ ...loginRequest, redirectStartPage: window.location.href });
}

export function startLogout(app: IPublicClientApplication): Promise<void> {
  return app.logoutRedirect();
}

export function useAuthToken(): () => Promise<string | null> {
  const { instance } = useMsal();
  return useCallback(() => acquireToken(instance), [instance]);
}
