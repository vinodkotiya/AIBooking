# Deployment guide

This guide provisions the booking app on Azure (Cosmos DB, App Service, Static Web Apps), binds `booking.onekarma.ai`, seeds the first tenant and user, and sets up GitHub Actions deployment.

Resources created by `infra/main.bicep`:

- Cosmos DB for NoSQL account with database `booking` and 7 containers. Local key auth is disabled, so only identities with data-plane RBAC can access it.
- App Service (Linux, Python 3.11) running the FastAPI backend, with a system-assigned managed identity that has the Cosmos DB Built-in Data Contributor role.
- Static Web App hosting the frontend.

## 1. Prerequisites

- Azure subscription where you can create resources and role assignments (Owner, or Contributor plus User Access Administrator).
- [Azure CLI](https://aka.ms/installazurecli) with Bicep (`az bicep install`; `az bicep version` to check).
- Signed in: `az login`.
- A GitHub repository containing this code (needed for step 8).
- A Microsoft Entra app registration (SPA) for admin sign-in. You need its tenant id and client (application) id.
- Access to the DNS zone for `onekarma.ai`.
- Python 3.11+ for seeding (step 6).

## 2. Parameters

| Parameter | Script flag (sh / ps1) | Default | Notes |
|---|---|---|---|
| subscription | `--subscription-id` / `-SubscriptionId` | required | Deploy-time input. |
| resource group | `--resource-group` / `-ResourceGroup` | required | Created if missing. |
| `location` | `--location` / `-Location` | required | Region for Cosmos and App Service. |
| `namePrefix` | `--name-prefix` / `-NamePrefix` | `onekarma-booking` | 2 to 20 characters. |
| `entraTenantId` | `--entra-tenant-id` / `-EntraTenantId` | required | Used to validate admin tokens. |
| `entraClientId` | `--entra-client-id` / `-EntraClientId` | required | Token audience. |
| `customDomain` | `--custom-domain` / `-CustomDomain` | `booking.onekarma.ai` | |
| `apiLocation` | `--api-location` / `-ApiLocation` | same as `location` | Region for the App Service plan and web app (use when `location` has no quota for the SKU). |
| `swaLocation` | `--swa-location` / `-SwaLocation` | `eastus2` | Static Web Apps supports a limited set of regions. |
| `bindCustomDomain` | `--bind-custom-domain` / `-BindCustomDomain` | `false` | Set only after DNS resolves (step 4). |
| `appServiceSku` | `--app-service-sku` / `-AppServiceSku` | `B1` | App Service plan SKU (for example `F1` when Basic quota is unavailable; Always On is disabled on F1). |

No secrets are passed or stored. The template sets no `COSMOS_KEY`.

## 3. Provision

Bash:

```bash
scripts/deploy.sh \
  --subscription-id <SUBSCRIPTION_ID> --resource-group rg-booking --location eastus \
  --entra-tenant-id <ENTRA_TENANT_ID> --entra-client-id <ENTRA_CLIENT_ID>
```

PowerShell (add `-WhatIf` to preview with `az deployment group what-if`, which changes nothing):

```powershell
./scripts/deploy.ps1 -SubscriptionId <SUBSCRIPTION_ID> -ResourceGroup rg-booking -Location eastus `
  -EntraTenantId <ENTRA_TENANT_ID> -EntraClientId <ENTRA_CLIENT_ID>
```

Equivalent raw commands:

```bash
az account set --subscription <SUBSCRIPTION_ID>
az group create --name rg-booking --location eastus
az deployment group create --resource-group rg-booking --template-file infra/main.bicep \
  --parameters location=eastus namePrefix=onekarma-booking \
               entraTenantId=<ENTRA_TENANT_ID> entraClientId=<ENTRA_CLIENT_ID> \
               customDomain=booking.onekarma.ai swaLocation=eastus2 bindCustomDomain=false
```

The deployment is idempotent. Re-running it is safe.

### Outputs

| Output | Meaning |
|---|---|
| `apiUrl` | Backend (Booking_API) URL. |
| `staticWebAppName` | Static Web App resource name. |
| `staticWebAppDefaultHostname` | Default `*.azurestaticapps.net` hostname. |
| `cosmosEndpoint` | Cosmos account endpoint. |
| `webAppName` | App Service name (use for `API_APP_NAME`). |
| `dnsRecords` | DNS records to create, for example `[{ "type": "CNAME", "name": "booking", "value": "<swa default hostname>", "ttl": 3600 }]`. |

The scripts print all of these. To read them later:

```bash
az deployment group show -g rg-booking -n <DEPLOYMENT_NAME> --query properties.outputs
```

## 4. Custom domain (booking.onekarma.ai)

DNS records are created manually at your DNS provider. The deployment does not touch DNS.

1. Create the record from `dnsRecords`:

   | Type | Name | Value | TTL |
   |---|---|---|---|
   | CNAME | `booking` | `<staticWebAppDefaultHostname>` | 3600 |

   For a subdomain, the CNAME alone is enough to validate ownership.
2. Optional TXT validation: if your provider cannot hold the CNAME before the domain is bound, request a token and publish it as a TXT record on `booking`, then add the CNAME:

   ```bash
   az staticwebapp hostname set -n <staticWebAppName> -g rg-booking \
     --hostname booking.onekarma.ai --validation-method dns-txt-token
   ```
3. Check propagation:

   ```bash
   nslookup booking.onekarma.ai
   ```

   The answer should show the Static Web App default hostname.
4. Re-run the deployment with the same arguments plus the bind flag:

   ```bash
   scripts/deploy.sh <same arguments as step 3> --bind-custom-domain
   ```
   ```powershell
   ./scripts/deploy.ps1 <same arguments as step 3> -BindCustomDomain
   ```
   Raw command: the same `az deployment group create` with `bindCustomDomain=true`.
5. If binding fails because DNS is not resolvable yet, wait for propagation (can take up to the record TTL or longer), confirm with `nslookup`, and run step 4 again. It is safe to repeat.

### Managed certificate

Static Web Apps issues and renews a free managed TLS certificate once the custom domain is bound. No certificate action is needed. Issuance can take a few minutes after binding.

## 5. Entra redirect URI and API URL

> **Workforce-only SSO (legacy).** This section describes redirect URIs for a workforce (single organization) app registration. Public self-service sign-in (any Gmail or other email address, tenant created on first sign-in) uses a Microsoft Entra External ID external tenant instead. Follow [section 10](#10-external-id-sign-in-setup) for that setup; its app registration and redirect URIs replace the ones below.

Add `https://booking.onekarma.ai` as a redirect URI under the app registration's Single-page application platform (Portal: Entra ID > App registrations > your app > Authentication). Add the Static Web App default hostname too if you want to sign in there.

```bash
az ad app update --id <ENTRA_CLIENT_ID> \
  --set spa.redirectUris='["https://booking.onekarma.ai","https://<staticWebAppDefaultHostname>"]'
```

This command replaces the whole list, so include any existing URIs (for example `http://localhost:5173`).

API URL options for the frontend:

- Separate backend (default in this setup): build the frontend with `VITE_API_BASE_URL=<apiUrl>`. The backend allows the browser origins listed in `FRONTEND_ORIGINS` (set by the template to the SWA default hostname and `https://booking.onekarma.ai`). If you add another origin, update that App Service setting. CORS is applied by FastAPI only; leave the App Service CORS blade empty.
- Linked backend: on a Standard-tier Static Web App you can link the App Service as the SWA backend (`az staticwebapp backends link`), which proxies `/api/*` through the SWA hostname and removes the need for CORS. The frontend then calls a relative `/api` URL. Set `VITE_API_BASE_URL` accordingly. The Free tier does not support linked backends.

## 6. Seed the first tenant and user

**Seeding is optional.** With External ID sign-in configured ([section 10](#10-external-id-sign-in-setup)), a tenant and admin user are created automatically the first time someone signs in and completes onboarding. Use this script only to pre-create a tenant (for example for a known customer or for local development without External ID). A tenant needs a slug (`^[a-z0-9]+(-[a-z0-9]+)*$`), a name, and an IANA timezone. The user needs the admin's email and optionally the Entra object id (`oid`). Admin sign-in matches by `oid` first, then by email, so you can seed with email only and the `oid` can be added later.

Cosmos local auth is disabled, so your own identity needs data-plane access. Grant it once:

```bash
az cosmosdb sql role assignment create -g rg-booking -a <cosmos account name> \
  --role-definition-id 00000000-0000-0000-0000-000000000002 \
  --principal-id $(az ad signed-in-user show --query id -o tsv) --scope "/"
```

Save as `seed_first_tenant.py` and run from `backend/` with the backend venv active (`pip install -r requirements.txt`):

```python
import asyncio, os
from azure.cosmos.aio import CosmosClient
from azure.identity.aio import DefaultAzureCredential
from bson import ObjectId

from app.db import Repositories, CONTAINER_NAMES
from app.tenancy.provisioning import create_tenant, create_user

ENDPOINT = os.environ["COSMOS_ENDPOINT"]            # the cosmosEndpoint output
DATABASE = os.environ.get("COSMOS_DATABASE", "booking")
SLUG, NAME, TZ = "acme", "Acme Salon", "America/New_York"
ADMIN_EMAIL = "owner@example.com"
ADMIN_OID = os.environ.get("ADMIN_OID") or None     # Entra object id; optional

async def main():
    async with DefaultAzureCredential() as cred, CosmosClient(ENDPOINT, credential=cred) as client:
        db = client.get_database_client(DATABASE)
        repos = Repositories(**{n: db.get_container_client(n) for n in CONTAINER_NAMES})
        tid = await create_tenant(repos, {"name": NAME, "tenant_slug": SLUG, "timezone": TZ})
        await create_user(repos, {"tenant_id": tid, "email": ADMIN_EMAIL,
                                  "oid": ADMIN_OID, "role": "admin"})
        print("tenant id:", tid)

asyncio.run(main())
```

`create_tenant` raises `SlugTaken` and `create_user` raises `UserExists` on duplicates and leaves nothing behind. Find your `oid` with `az ad signed-in-user show --query id -o tsv` (or the user's object id in Entra).

Once sign-in is configured (section 10) and the seeded user signs in with the same email or `oid`, the admin pages work. No further Azure change is needed for this.

## 7. Verify

- `https://<apiUrl>/` responds (health) and `https://booking.onekarma.ai/` shows the landing page.
- `https://booking.onekarma.ai/book/acme` loads the seeded tenant's booking page.

## 8. GitHub Actions deployment

The workflow `.github/workflows/deploy.yml` runs on push to `main`: tests first, then backend and frontend deploys in parallel. Credentials are GitHub secrets only. Settings > Secrets and variables > Actions.

Secrets:

| Name | Value |
|---|---|
| `AZURE_CLIENT_ID` | Client id of the deployment app registration (OIDC). |
| `AZURE_TENANT_ID` | Entra tenant id. |
| `AZURE_SUBSCRIPTION_ID` | Subscription id. |
| `AZURE_STATIC_WEB_APPS_API_TOKEN` | Static Web App deployment token. |

Variables:

| Name | Value |
|---|---|
| `API_APP_NAME` | `webAppName` output. |
| `API_BASE_URL` | `apiUrl` output **plus the `/api` suffix**, e.g. `https://<app>.azurewebsites.net/api` (passed to the build as `VITE_API_BASE_URL`). |
| `VITE_ENTRA_CLIENT_ID` | Entra client id of the SPA app registration. |
| `VITE_ENTRA_TENANT_ID` | Entra tenant id. |

Fetch the Static Web App deployment token:

```bash
az staticwebapp secrets list -n <staticWebAppName> -g rg-booking --query properties.apiKey -o tsv
```

Set up OIDC (no stored Azure password). Create a separate app registration for deployments (or reuse one) and add a federated credential for the repository:

```bash
az ad app create --display-name booking-github-deploy        # note appId
az ad sp create --id <DEPLOY_APP_ID>

az ad app federated-credential create --id <DEPLOY_APP_ID> --parameters '{
  "name": "github-main",
  "issuer": "https://token.actions.githubusercontent.com",
  "subject": "repo:<GITHUB_OWNER>/<GITHUB_REPO>:ref:refs/heads/main",
  "audiences": ["api://AzureADTokenExchange"]
}'

az role assignment create --assignee <DEPLOY_APP_ID> --role Contributor \
  --scope /subscriptions/<SUBSCRIPTION_ID>/resourceGroups/rg-booking
```

Use `<DEPLOY_APP_ID>` as `AZURE_CLIENT_ID`. The role is scoped to the resource group only.

Note: GitHub repositories may present an immutable-ID subject format, `repo:<owner>@<ownerId>/<repo>@<repoId>:ref:refs/heads/main`. If login fails with `AADSTS700213` (no matching federated identity record), copy the exact subject from the error message into an additional federated credential (keep the plain one if you like).

## 9. Local development with the Cosmos emulator

1. Start the [Azure Cosmos DB emulator](https://learn.microsoft.com/azure/cosmos-db/emulator) (Windows installer or the Linux Docker image). Default endpoint `https://localhost:8081`.
2. Configure `backend/.env` (see `backend/.env.example`):

   ```
   COSMOS_ENDPOINT=https://localhost:8081
   COSMOS_KEY=<the emulator's well-known key from its documentation>
   COSMOS_DATABASE=booking
   FRONTEND_ORIGINS=http://localhost:5173
   ```

   A non-empty `COSMOS_KEY` selects key auth. Leave it empty to use `DefaultAzureCredential`.
3. Create the database and containers (the app does not create them):

   ```bash
   cd backend
   python scripts/init_cosmos.py
   ```

   The script uses the container table in `app/repo/specs.py`, including unique-key policies.
4. Run the API with `uvicorn app.main:app --reload` and the frontend with `npm run dev` in `frontend/`.
5. The emulator uses a self-signed certificate. Trust it (export from the emulator and add it to your trust store or set `SSL_CERT_FILE`) or the Python client will reject the connection.

Backend tests do not need the emulator: they use an in-memory `Fake_Container`. Run `pytest` in `backend/`.

### Running the API locally

Run the API from `backend/` with auto-reload so it never serves stale code:

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --port 8000 --reload
```

- Restart the API after you pull or change backend code. A process started before a model change silently ignores new request fields (for example `hide_price` on a duration row).
- If you run against live Cosmos with your own identity and `az login` has expired, public and admin requests return a logged `503 {"detail": "Service temporarily unavailable"}` instead of a bare 500. Check the uvicorn log for the exception, run `az login`, and retry.

## 10. External ID sign-in setup

This enables self-service sign-up and sign-in with an email one-time passcode (no password, no social providers) through a Microsoft Entra External ID external tenant. Anyone with an email address (Gmail included) can sign in, and a booking tenant is created for them on first sign-in. The backend validates the resulting access tokens using the issuer, JWKS URL, and audiences configured below.

### 10.1 Create the external tenant

1. Open the [Microsoft Entra admin center](https://entra.microsoft.com).
2. Go to **Entra ID > Overview > Manage tenants > Create**.
3. Select **External** and continue. Enter a tenant name, a domain name (this is the `<subdomain>` in `<subdomain>.ciamlogin.com`), and a location. Create it.
4. Switch to the new tenant (Manage tenants > select it > Switch). Copy its **Tenant ID** from Overview.

### 10.2 Register the application (single tenant)

In the external tenant: **Entra ID > App registrations > New registration**.

> **Warning:** create the app registration while switched to the external tenant. Check the current directory in **Settings > Directories**. An app created in the workforce/Default Directory does not appear in the user flow's **Applications** list, and sign-up is not offered.

1. Name: `booking`. Supported account types: **Accounts in this organizational directory only (single tenant)**.
2. Leave the redirect URI empty and register. Copy the **Application (client) ID**.
3. **Authentication > Add a platform > Single-page application**. Add these redirect URIs:
   - `https://booking.onekarma.ai`
   - `https://booking.onekarma.ai/admin`
   - `http://localhost:5173`
   - `http://localhost:5173/admin`

   Leave implicit grant boxes unchecked. Save.

### 10.3 Expose an API

1. **Expose an API**. Next to **Application ID URI** select **Add** and accept the default `api://<client-id>`. Save.
2. **Add a scope**: name `access_as_user`, who can consent **Admins and users**, display name and description such as "Access the booking API as the signed-in user", state **Enabled**.

### 10.4 Access token version 2 and the email claim

1. **Manifest**. In the new Microsoft Graph app manifest editor set `requestedAccessTokenVersion` to `2` under `api`. In the legacy (AAD Graph) manifest set `accessTokenAcceptedVersion` to `2`. Save.
2. **Token configuration > Add optional claim > Access** token type > check **email**. Accept the prompt to add the Microsoft Graph `email` permission if shown.

### 10.5 API permissions and admin consent

1. **API permissions > Add a permission > My APIs > booking** > Delegated permissions > `access_as_user`.
2. **Add a permission > Microsoft Graph > Delegated permissions**: `openid`, `offline_access`, `email`, `profile`.
3. Select **Grant admin consent for `<tenant>`** and confirm. All rows should show "Granted".

### 10.6 User flow

1. **External Identities > User flows > New user flow**.
2. Name it (for example `signup-signin`), type **Sign up and sign in**.
3. Identity providers: select **Email one-time passcode** only. Do not enable **Email with password** or any social provider.
4. User attributes: collect **Display Name**.
5. Create the flow, open it, choose **Applications > Add application**, and select `booking`.

### 10.7 Read the issuer and JWKS URL

Open this URL in a browser (replace the placeholders):

```
https://<subdomain>.ciamlogin.com/<tenant-id>/v2.0/.well-known/openid-configuration
```

Copy two values from the JSON:

- `issuer`: this is `AUTH_ISSUERS`. The issuer host uses the tenant id, not the subdomain.
- `jwks_uri`: this is `AUTH_JWKS_URL`.

### 10.8 Filled-in example for this deployment

| Item | Value |
|---|---|
| Tenant ID | `0e2497fb-2b38-4816-b9fc-16ca10faaa96` |
| Subdomain | `onekarma` |
| Client ID | `11109ae8-86b3-4e9f-b50b-e2f4d1f1aa9b` |
| Authority (`VITE_ENTRA_AUTHORITY`) | `https://onekarma.ciamlogin.com/0e2497fb-2b38-4816-b9fc-16ca10faaa96` |
| Issuer (`AUTH_ISSUERS`) | `https://0e2497fb-2b38-4816-b9fc-16ca10faaa96.ciamlogin.com/0e2497fb-2b38-4816-b9fc-16ca10faaa96/v2.0` |
| JWKS URL (`AUTH_JWKS_URL`) | `https://onekarma.ciamlogin.com/0e2497fb-2b38-4816-b9fc-16ca10faaa96/discovery/v2.0/keys` |
| Audiences (`AUTH_AUDIENCES`) | `11109ae8-86b3-4e9f-b50b-e2f4d1f1aa9b,api://11109ae8-86b3-4e9f-b50b-e2f4d1f1aa9b` |
| API scope (`VITE_ENTRA_API_SCOPE`) | `api://11109ae8-86b3-4e9f-b50b-e2f4d1f1aa9b/access_as_user` |

### 10.9 GitHub variables (frontend build)

Settings > Secrets and variables > Actions > Variables. These replace the workforce values from section 8.

| Name | Value |
|---|---|
| `VITE_ENTRA_AUTHORITY` | `https://<subdomain>.ciamlogin.com/<tenant-id>` |
| `VITE_ENTRA_CLIENT_ID` | `<client-id>` |
| `VITE_ENTRA_TENANT_ID` | `<tenant-id>` |
| `VITE_ENTRA_API_SCOPE` | `api://<client-id>/access_as_user` |

### 10.10 App Service settings (backend)

| Setting | Value |
|---|---|
| `AUTH_ISSUERS` | The `issuer` from 10.7. Comma-separated for several. |
| `AUTH_JWKS_URL` | The `jwks_uri` from 10.7. |
| `AUTH_AUDIENCES` | `<client-id>,api://<client-id>` |
| `ONBOARDING_RATE_LIMIT` | Max onboarding requests per user per window (default `5`). |
| `ONBOARDING_RATE_WINDOW_SECONDS` | Window length in seconds (default `60`). |
| `ENTRA_CLIENT_ID` / `ENTRA_TENANT_ID` | The external tenant's client id and tenant id. |

Set them with the portal (App Service > Environment variables) or the CLI:

```bash
az webapp config appsettings set -g rg-booking -n <webAppName> --settings \
  AUTH_ISSUERS="https://<tenant-id>.ciamlogin.com/<tenant-id>/v2.0" \
  AUTH_JWKS_URL="https://<subdomain>.ciamlogin.com/<tenant-id>/discovery/v2.0/keys" \
  AUTH_AUDIENCES="<client-id>,api://<client-id>" \
  ONBOARDING_RATE_LIMIT=5 ONBOARDING_RATE_WINDOW_SECONDS=60 \
  ENTRA_CLIENT_ID=<client-id> ENTRA_TENANT_ID=<tenant-id>
```

Alternatively pass the auth values through the deploy script so they are applied by the template (added by task 9.4):

| Bicep parameter | Bash flag | PowerShell flag |
|---|---|---|
| `authIssuers` | `--auth-issuers` | `-AuthIssuers` |
| `authJwksUrl` | `--auth-jwks-url` | `-AuthJwksUrl` |
| `authAudiences` | `--auth-audiences` | `-AuthAudiences` |

```bash
scripts/deploy.sh <same arguments as step 3> \
  --auth-issuers "https://<tenant-id>.ciamlogin.com/<tenant-id>/v2.0" \
  --auth-jwks-url "https://<subdomain>.ciamlogin.com/<tenant-id>/discovery/v2.0/keys" \
  --auth-audiences "<client-id>,api://<client-id>"
```
```powershell
./scripts/deploy.ps1 <same arguments as step 3> `
  -AuthIssuers "https://<tenant-id>.ciamlogin.com/<tenant-id>/v2.0" `
  -AuthJwksUrl "https://<subdomain>.ciamlogin.com/<tenant-id>/discovery/v2.0/keys" `
  -AuthAudiences "<client-id>,api://<client-id>"
```

When these values are empty the backend falls back to the workforce defaults derived from `ENTRA_TENANT_ID` and `ENTRA_CLIENT_ID`.

### 10.11 Redeploy

Changed variables and settings only take effect after a new build and restart:

1. Re-run the GitHub Actions workflow (push to `main`, or Actions > Deploy > Re-run all jobs) so the frontend is rebuilt with the new `VITE_ENTRA_*` values and the backend is redeployed.
2. If you changed only App Service settings, restart the app: `az webapp restart -g rg-booking -n <webAppName>`.

### 10.12 Verify

1. Open `https://booking.onekarma.ai` and choose sign in.
2. Enter a Gmail address, request the one-time passcode, and enter the code from the email.
3. On first sign-in the onboarding page appears. Complete it and confirm you land on the admin pages with a new tenant.
4. Sign out and in again with the same address. You should go straight to the admin pages.

### 10.13 Troubleshooting 401 responses

1. In the browser dev tools Network tab, copy the `Authorization: Bearer <token>` value of a failing API call (without the word `Bearer`).
2. Paste it into [jwt.ms](https://jwt.ms) to decode it. The token is decoded in your browser. Only do this with your own test tokens.
3. Check these claims:

   | Claim | Expected |
   |---|---|
   | `iss` | Exactly one of the `AUTH_ISSUERS` values. If it is `https://sts.windows.net/...`, the token is v1: redo 10.4 step 1. |
   | `aud` | One of the `AUTH_AUDIENCES` values (`<client-id>` or `api://<client-id>`). |
   | `email` | Present. If missing, redo 10.4 step 2. |
   | `scp` | Contains `access_as_user`. |
   | `exp` | Not in the past. |

4. Fix the App Service setting or app registration that does not match, restart the app, and sign in again to get a fresh token.

## 11. Email notifications (Azure Communication Services)

The API emails the tenant admin, the provider and the customer when a booking is created, confirmed or cancelled, and when an admin clicks **Remind** in Admin > Bookings. Delivery uses Azure Communication Services (ACS) Email. **Email stays off while the settings are empty**: the API logs "email not configured" and bookings work as before.

### 11.1 Create the resources

1. Portal > **Create a resource** > **Email Communication Services**. Choose the resource group and a name, then create it.
2. Open it > **Provision domains** > **Add domain**:
   - **Azure managed domain**: one click, gives a `*.azurecomm.net` sender. Good for a first test (low sending limits).
   - **Custom domain** (for example `onekarma.ai`): enter the domain, then add the TXT (domain verification), SPF and the two DKIM CNAME records shown in the portal at your DNS provider, and select **Verify**. Wait until the domain and SPF/DKIM show **Verified**.
3. Open the domain > **MailFrom addresses** (or **Sender usernames**) and pick the sender, for example `noreply@onekarma.ai` (`DoNotReply@<guid>.azurecomm.net` for the managed domain).
4. Portal > **Create a resource** > **Communication Services**. Create it in the same resource group.
5. Open the Communication Service > **Email** > **Domains** > **Connect domain**, and select the domain from step 2.

### 11.2 App Service settings

| Setting | Value |
|---|---|
| `EMAIL_SENDER` | The sender address from step 3, for example `noreply@onekarma.ai`. Required. |
| `ACS_EMAIL_CONNECTION_STRING` | Communication Service > **Keys** > **Connection string**. A secret: set it only as an App Service setting, never in the repository. |
| `ACS_EMAIL_ENDPOINT` | Communication Service > **Overview** endpoint, `https://<name>.communication.azure.com`. Used only when the connection string is empty. |

Use one of the two credentials:

- **Connection string (simplest).** Set `ACS_EMAIL_CONNECTION_STRING` and `EMAIL_SENDER`.
- **Managed identity (no secret).** Set `ACS_EMAIL_ENDPOINT` and `EMAIL_SENDER`, leave the connection string empty, and give the web app's system-assigned identity a role on the Communication Service: Communication Service > **Access control (IAM)** > **Add role assignment** > role **Contributor** (or a custom role that includes `Microsoft.Communication/CommunicationServices/Write`) > assign to **Managed identity** > the App Service. Role changes can take a few minutes.

CLI:

```bash
az webapp config appsettings set -g rg-booking -n <webAppName> --settings \
  EMAIL_SENDER="noreply@onekarma.ai" \
  ACS_EMAIL_CONNECTION_STRING="<connection string from the portal>"
```

For the managed identity option use `ACS_EMAIL_ENDPOINT="https://<name>.communication.azure.com"` instead of the connection string.

> **Re-running the Bicep deployment.** The template defines the App Service settings as a full list, so a re-run of `scripts/deploy.sh` or `deploy.ps1` resets any setting that is not in the template. The template can carry `EMAIL_SENDER` and `ACS_EMAIL_ENDPOINT` (Bicep parameters `emailSender` and `acsEmailEndpoint`, empty by default), but it never carries `ACS_EMAIL_CONNECTION_STRING`. After a re-provision, set the connection string again (or use the managed identity option with the two Bicep parameters passed). The GitHub Actions workflow only deploys code and does not touch App Service settings.

Optionally, in Admin > Profile, set **Notification email** to send admin copies to one address. If empty, they go to every admin user of the tenant.

### 11.3 Restart

```bash
az webapp restart -g rg-booking -n <webAppName>
```

Settings are read at startup, so the restart is required.

### 11.4 Verify

1. Make a test booking on `https://booking.onekarma.ai/book/<slug>` with an email address you can read. Make sure the provider has a contact email.
2. Check the inboxes of the customer, the provider and the admin (or the notification email). Check the spam folder on first use.
3. In Admin > Bookings click **Remind** on the booking. A second message goes to each party. A second click within a minute shows "A reminder was sent recently. Try again in a minute."
4. If nothing arrives, open App Service > **Log stream**. "email not configured" means a setting is empty or the app was not restarted. A send error shows the exception type and booking id (the connection string is never logged). Also check the domain is verified and connected (11.1) and, for managed identity, the role assignment (11.2).

### 11.5 Manage links and public base URL

Booking emails contain a manage link that lets the customer view, reschedule or cancel a booking. The API builds that link from the `PUBLIC_BASE_URL` setting, so the value must be the address customers use to reach the site.

- The default is `https://booking.onekarma.ai`. The Bicep parameter `publicBaseUrl` maps to the `PUBLIC_BASE_URL` App Service setting and carries the same default, so a standard deployment needs no action.
- In production, set it only when the public site differs from the default (for example a different custom domain). Pass `publicBaseUrl` to the deployment, or set it by hand and restart the app:

  ```bash
  az webapp config appsettings set -g rg-booking -n <webAppName> --settings PUBLIC_BASE_URL="https://<your-domain>"
  az webapp restart -g rg-booking -n <webAppName>
  ```

- For local development set `PUBLIC_BASE_URL=http://localhost:5173` in `backend/.env`.
- **Logging.** Manage links carry a secret token in the path. Do not forward `/api/public/manage/*` request paths to shared log sinks (for example Log Analytics, Application Insights request logs or a reverse proxy access log shipped elsewhere), or filter the token out first.
