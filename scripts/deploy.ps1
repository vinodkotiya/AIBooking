<#
.SYNOPSIS
  Provisions the booking infrastructure (Cosmos DB, App Service, Static Web App) with infra/main.bicep.

.DESCRIPTION
  Idempotent. Re-run with -BindCustomDomain after the DNS CNAME resolves to bind the custom domain.
  With -WhatIf, runs `az deployment group what-if` and changes nothing. No secrets are used or printed.

.EXAMPLE
  ./scripts/deploy.ps1 -SubscriptionId <id> -ResourceGroup rg-booking -Location eastus `
    -EntraTenantId <tenant> -EntraClientId <client>
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter(Mandatory = $true)] [string] $SubscriptionId,
    [Parameter(Mandatory = $true)] [string] $ResourceGroup,
    [Parameter(Mandatory = $true)] [string] $Location,
    [string] $NamePrefix = 'onekarma-booking',
    [Parameter(Mandatory = $true)] [string] $EntraTenantId,
    [Parameter(Mandatory = $true)] [string] $EntraClientId,
    [string] $CustomDomain = 'booking.onekarma.ai',
    [string] $ApiLocation,
    [string] $SwaLocation = 'eastus2',
    [string] $AppServiceSku = 'B1',
    [string] $AuthIssuers = '',
    [string] $AuthJwksUrl = '',
    [string] $AuthAudiences = '',
    [switch] $BindCustomDomain
)

$ErrorActionPreference = 'Stop'
if (-not $ApiLocation) { $ApiLocation = $Location }

function Assert-AzSuccess([string] $What) {
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE)." }
}

# Template path relative to this script (scripts/ -> ../infra/main.bicep)
$templateFile = Join-Path (Split-Path -Parent $PSScriptRoot) 'infra/main.bicep'
if ($PSScriptRoot -eq '' -or -not $PSScriptRoot) { $templateFile = Join-Path (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)) 'infra/main.bicep' }
if (-not (Test-Path $templateFile)) { throw "Template not found: $templateFile" }

# 1. Azure CLI installed and logged in
if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
    throw 'Azure CLI (az) is not installed. Install it from https://aka.ms/installazurecli and retry.'
}
az account show --output none 2>$null
if ($LASTEXITCODE -ne 0) { throw "Not logged in to Azure. Run 'az login' and retry." }

# 2. Subscription
az account set --subscription $SubscriptionId
Assert-AzSuccess 'az account set'

# 3. Resource group
$rgExists = (az group exists --name $ResourceGroup --output tsv)
Assert-AzSuccess 'az group exists'
if ($rgExists -ne 'true' -and $PSCmdlet.ShouldProcess($ResourceGroup, "Create resource group in $Location")) {
    az group create --name $ResourceGroup --location $Location --output none
    Assert-AzSuccess 'az group create'
}

# 4. Deployment
$bind = if ($BindCustomDomain) { 'true' } else { 'false' }
$parameters = @(
    "location=$Location"
    "apiLocation=$ApiLocation"
    "namePrefix=$NamePrefix"
    "entraTenantId=$EntraTenantId"
    "entraClientId=$EntraClientId"
    "customDomain=$CustomDomain"
    "swaLocation=$SwaLocation"
    "bindCustomDomain=$bind"
    "appServiceSku=$AppServiceSku"
)
# Optional external-IdP auth settings: passed only when supplied.
if ($AuthIssuers)   { $parameters += "authIssuers=$AuthIssuers" }
if ($AuthJwksUrl)   { $parameters += "authJwksUrl=$AuthJwksUrl" }
if ($AuthAudiences) { $parameters += "authAudiences=$AuthAudiences" }

if ($WhatIfPreference) {
    Write-Host 'WhatIf: running deployment what-if; nothing will be changed.'
    az deployment group what-if --resource-group $ResourceGroup --template-file $templateFile --parameters $parameters
    Assert-AzSuccess 'az deployment group what-if'
    return
}

Write-Host "Deploying $templateFile to resource group '$ResourceGroup' (bindCustomDomain=$bind)..."
$json = az deployment group create `
    --resource-group $ResourceGroup `
    --template-file $templateFile `
    --parameters $parameters `
    --query properties.outputs `
    --output json
Assert-AzSuccess 'az deployment group create'

$outputs = ($json -join "`n") | ConvertFrom-Json

# 5. Outputs
Write-Host ''
Write-Host 'Deployment outputs'
Write-Host '------------------'
Write-Host "apiUrl                      : $($outputs.apiUrl.value)"
Write-Host "staticWebAppName            : $($outputs.staticWebAppName.value)"
Write-Host "staticWebAppDefaultHostname : $($outputs.staticWebAppDefaultHostname.value)"
Write-Host "cosmosEndpoint              : $($outputs.cosmosEndpoint.value)"
Write-Host "webAppName                  : $($outputs.webAppName.value)"

Write-Host ''
Write-Host "DNS records to create for $CustomDomain"
Write-Host '--------------------------------------'
foreach ($r in @($outputs.dnsRecords.value)) {
    Write-Host ("{0,-6} name={1}  value={2}  ttl={3}" -f $r.type, $r.name, $r.value, $r.ttl)
}

Write-Host ''
Write-Host 'Next steps'
Write-Host '----------'
if ($BindCustomDomain) {
    Write-Host "1. If binding failed because DNS is not resolvable yet, wait for propagation and rerun this script with -BindCustomDomain."
    Write-Host "2. Add https://$CustomDomain as a SPA redirect URI on the Entra app registration."
} else {
    Write-Host "1. At your DNS provider, create the CNAME record(s) listed above."
    Write-Host "2. Wait until '$CustomDomain' resolves (for example: nslookup $CustomDomain)."
    Write-Host "3. Rerun this script with the same arguments plus -BindCustomDomain to bind the domain and issue the managed certificate."
    Write-Host "4. Add https://$CustomDomain as a SPA redirect URI on the Entra app registration."
}
