import { PublicClientApplication, type Configuration } from "@azure/msal-browser";

/** Single Entra app registration shared by all tenants. IDs come from env only. */
const clientId: string = import.meta.env.VITE_ENTRA_CLIENT_ID ?? "";
const entraTenant: string = import.meta.env.VITE_ENTRA_TENANT_ID ?? "organizations";

const authority: string =
  import.meta.env.VITE_ENTRA_AUTHORITY || `https://login.microsoftonline.com/${entraTenant}`;
/** External ID (CIAM) hosts must be declared as known authorities. */
const knownAuthorities: string[] = authority.includes("ciamlogin.com") ? [new URL(authority).host] : [];

export const msalConfig: Configuration = {
  auth: {
    clientId,
    authority,
    knownAuthorities,
    redirectUri: typeof window !== "undefined" ? `${window.location.origin}/admin` : undefined,
    postLogoutRedirectUri: typeof window !== "undefined" ? window.location.origin : undefined,
  },
  cache: { cacheLocation: "sessionStorage" },
};

export const apiScopes: string[] = [
  import.meta.env.VITE_ENTRA_API_SCOPE ?? `api://${clientId}/access_as_user`,
];

export const loginRequest = { scopes: apiScopes };

export const msalInstance = new PublicClientApplication(msalConfig);
