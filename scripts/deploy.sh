#!/usr/bin/env bash
# Provision the booking infrastructure (Cosmos DB, App Service, Static Web App).
# Usage:
#   scripts/deploy.sh --subscription-id <id> --resource-group <rg> --location <region> \
#     --entra-tenant-id <id> --entra-client-id <id> [--name-prefix onekarma-booking] \
#     [--custom-domain booking.onekarma.ai] [--api-location <region>] [--swa-location eastus2] [--app-service-sku B1] [--bind-custom-domain] \
#     [--auth-issuers <csv>] [--auth-jwks-url <url>] [--auth-audiences <csv>]
# No secrets are accepted or printed. Re-run with --bind-custom-domain once the DNS CNAME resolves.
set -euo pipefail

SUBSCRIPTION_ID=""
RESOURCE_GROUP=""
LOCATION=""
NAME_PREFIX="onekarma-booking"
ENTRA_TENANT_ID=""
ENTRA_CLIENT_ID=""
CUSTOM_DOMAIN="booking.onekarma.ai"
SWA_LOCATION="eastus2"
API_LOCATION=""
BIND_CUSTOM_DOMAIN="false"
APP_SERVICE_SKU="B1"
AUTH_ISSUERS=""
AUTH_JWKS_URL=""
AUTH_AUDIENCES=""

usage() {
  sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'
}

die() { echo "Error: $*" >&2; exit 1; }

need_value() {
  [[ $# -ge 2 && -n "$2" ]] || die "Option $1 requires a value."
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --subscription-id)   need_value "$@"; SUBSCRIPTION_ID="$2"; shift 2 ;;
    --resource-group)    need_value "$@"; RESOURCE_GROUP="$2"; shift 2 ;;
    --location)          need_value "$@"; LOCATION="$2"; shift 2 ;;
    --name-prefix)       need_value "$@"; NAME_PREFIX="$2"; shift 2 ;;
    --entra-tenant-id)   need_value "$@"; ENTRA_TENANT_ID="$2"; shift 2 ;;
    --entra-client-id)   need_value "$@"; ENTRA_CLIENT_ID="$2"; shift 2 ;;
    --custom-domain)     need_value "$@"; CUSTOM_DOMAIN="$2"; shift 2 ;;
    --api-location)      need_value "$@"; API_LOCATION="$2"; shift 2 ;;
    --swa-location)      need_value "$@"; SWA_LOCATION="$2"; shift 2 ;;
    --app-service-sku)   need_value "$@"; APP_SERVICE_SKU="$2"; shift 2 ;;
    --auth-issuers)      need_value "$@"; AUTH_ISSUERS="$2"; shift 2 ;;
    --auth-jwks-url)     need_value "$@"; AUTH_JWKS_URL="$2"; shift 2 ;;
    --auth-audiences)    need_value "$@"; AUTH_AUDIENCES="$2"; shift 2 ;;
    --bind-custom-domain) BIND_CUSTOM_DOMAIN="true"; shift ;;
    -h|--help)           usage; exit 0 ;;
    *)                   usage >&2; die "Unknown option: $1" ;;
  esac
done

[[ -n "$SUBSCRIPTION_ID" ]]  || die "--subscription-id is required."
[[ -n "$RESOURCE_GROUP" ]]   || die "--resource-group is required."
[[ -n "$LOCATION" ]]         || die "--location is required."
[[ -n "$ENTRA_TENANT_ID" ]]  || die "--entra-tenant-id is required."
[[ -n "$ENTRA_CLIENT_ID" ]]  || die "--entra-client-id is required."

API_LOCATION="${API_LOCATION:-$LOCATION}"
command -v az >/dev/null 2>&1 || die "Azure CLI (az) is not installed."

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMPLATE="$SCRIPT_DIR/../infra/main.bicep"
[[ -f "$TEMPLATE" ]] || die "Template not found: $TEMPLATE"

if ! az account show >/dev/null 2>&1; then
  die "Not logged in to Azure. Run 'az login' first."
fi

echo "Selecting subscription $SUBSCRIPTION_ID"
az account set --subscription "$SUBSCRIPTION_ID"

echo "Ensuring resource group $RESOURCE_GROUP in $LOCATION"
if [[ "$(az group exists --name "$RESOURCE_GROUP" --output tsv)" != "true" ]]; then
  az group create --name "$RESOURCE_GROUP" --location "$LOCATION" --output none
fi

DEPLOYMENT_NAME="booking-$(date +%Y%m%d%H%M%S)"
echo "Deploying $TEMPLATE as $DEPLOYMENT_NAME (bindCustomDomain=$BIND_CUSTOM_DOMAIN)"
PARAMS=(
  "location=$LOCATION"
  "apiLocation=$API_LOCATION"
  "namePrefix=$NAME_PREFIX"
  "entraTenantId=$ENTRA_TENANT_ID"
  "entraClientId=$ENTRA_CLIENT_ID"
  "customDomain=$CUSTOM_DOMAIN"
  "swaLocation=$SWA_LOCATION"
  "bindCustomDomain=$BIND_CUSTOM_DOMAIN"
  "appServiceSku=$APP_SERVICE_SKU"
)
[[ -z "$AUTH_ISSUERS" ]]   || PARAMS+=("authIssuers=$AUTH_ISSUERS")
[[ -z "$AUTH_JWKS_URL" ]]  || PARAMS+=("authJwksUrl=$AUTH_JWKS_URL")
[[ -z "$AUTH_AUDIENCES" ]] || PARAMS+=("authAudiences=$AUTH_AUDIENCES")

az deployment group create \
  --resource-group "$RESOURCE_GROUP" \
  --name "$DEPLOYMENT_NAME" \
  --template-file "$TEMPLATE" \
  --parameters "${PARAMS[@]}" \
  --output none

# Output names match infra/main.bicep.
out() {
  az deployment group show --resource-group "$RESOURCE_GROUP" \
    --name "$DEPLOYMENT_NAME" --query "properties.outputs.$1.value" --output tsv
}

echo
echo "Deployment outputs"
echo "  apiUrl                      : $(out apiUrl)"
echo "  staticWebAppName            : $(out staticWebAppName)"
echo "  staticWebAppDefaultHostname : $(out staticWebAppDefaultHostname)"
echo "  cosmosEndpoint              : $(out cosmosEndpoint)"
echo "  webAppName                  : $(out webAppName)"
echo
echo "DNS records to create at your DNS provider:"
az deployment group show --resource-group "$RESOURCE_GROUP" --name "$DEPLOYMENT_NAME" \
  --query "properties.outputs.dnsRecords.value" --output table

SWA_HOST="$(out staticWebAppDefaultHostname)"
cat <<EOF

Next steps:
  1. Create the DNS record above (CNAME ${CUSTOM_DOMAIN%%.*} -> $SWA_HOST).
  2. Wait until 'nslookup $CUSTOM_DOMAIN' resolves to $SWA_HOST.
  3. Re-run this script with the same arguments plus --bind-custom-domain.
     If binding fails because DNS has not propagated, wait and run it again.
  4. Add https://$CUSTOM_DOMAIN as a SPA redirect URI on the Entra app registration.
EOF
