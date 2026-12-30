import { useMsal } from "@azure/msal-react";
import { useState } from "react";
import { loginRequest } from "../../auth/msalConfig";

/** Starts the MSAL redirect login. A rejection sets `error` and leaves callers enabled. */
export function useSignIn() {
  const { instance } = useMsal();
  const [error, setError] = useState<string | null>(null);

  const signIn = async () => {
    setError(null);
    try {
      await instance.loginRedirect(loginRequest);
    } catch {
      setError("Sign in did not complete. Please try again.");
    }
  };

  return { signIn, error };
}
