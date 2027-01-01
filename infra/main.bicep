targetScope = 'resourceGroup'

@description('Azure region for Cosmos DB and App Service.')
param location string = resourceGroup().location

@description('Prefix for resource names.')
@minLength(2)
@maxLength(20)
param namePrefix string

@description('Custom domain for the Static Web App.')
param customDomain string = 'booking.onekarma.ai'

@description('Bind the custom domain. Set to true only after the DNS CNAME resolves.')
param bindCustomDomain bool = false

@description('Microsoft Entra tenant id used to validate admin tokens.')
param entraTenantId string

@description('Microsoft Entra client id (audience) of the app registration.')
param entraClientId string

@description('Optional comma-separated list of accepted token issuers (AUTH_ISSUERS).')
param authIssuers string = ''

@description('Optional JWKS URL used to validate token signatures (AUTH_JWKS_URL).')
param authJwksUrl string = ''

@description('Optional comma-separated list of accepted token audiences (AUTH_AUDIENCES).')
param authAudiences string = ''

@description('Optional ACS Email endpoint (ACS_EMAIL_ENDPOINT) for managed identity sending.')
param acsEmailEndpoint string = ''

@description('Optional sender address for booking emails (EMAIL_SENDER).')
param emailSender string = ''

@description('Public site base URL used to build manage links in emails (PUBLIC_BASE_URL).')
param publicBaseUrl string = 'https://booking.onekarma.ai'

@description('Region for the App Service plan and web app. Defaults to location.')
param apiLocation string = location
@description('Region for the Static Web App (limited set of regions).')
param swaLocation string = 'eastus2'

@description('App Service plan SKU.')
param appServiceSku string = 'B1'

var suffix = uniqueString(resourceGroup().id)
var prefix = toLower(replace(namePrefix, '_', '-'))
var cosmosAccountName = take('${prefix}-cos-${suffix}', 44)
var webAppName = take('${prefix}-api-${suffix}', 60)
var planName = take('${prefix}-plan-${suffix}', 40)
var staticSiteName = take('${prefix}-web-${suffix}', 40)
var databaseName = 'booking'

module staticWebApp 'modules/staticwebapp.bicep' = {
  name: 'staticwebapp'
  params: {
    name: staticSiteName
    location: swaLocation
  }
}

module cosmos 'modules/cosmos.bicep' = {
  name: 'cosmos'
  params: {
    accountName: cosmosAccountName
    location: location
    databaseName: databaseName
  }
}

module appService 'modules/appservice.bicep' = {
  name: 'appservice'
  params: {
    webAppName: webAppName
    planName: planName
    location: apiLocation
    sku: appServiceSku
    cosmosEndpoint: cosmos.outputs.endpoint
    cosmosDatabase: databaseName
    frontendOrigins: 'https://${staticWebApp.outputs.defaultHostname},https://${customDomain}'
    entraTenantId: entraTenantId
    entraClientId: entraClientId
    authIssuers: authIssuers
    authJwksUrl: authJwksUrl
    authAudiences: authAudiences
    acsEmailEndpoint: acsEmailEndpoint
    emailSender: emailSender
    publicBaseUrl: publicBaseUrl
  }
}

module rbac 'modules/rbac.bicep' = {
  name: 'rbac'
  params: {
    cosmosAccountName: cosmos.outputs.accountName
    principalId: appService.outputs.principalId
  }
}

module domain 'modules/domain.bicep' = if (bindCustomDomain) {
  name: 'domain'
  params: {
    staticSiteName: staticWebApp.outputs.name
    customDomain: customDomain
  }
}

output apiUrl string = appService.outputs.apiUrl
output staticWebAppName string = staticWebApp.outputs.name
output staticWebAppDefaultHostname string = staticWebApp.outputs.defaultHostname
output cosmosEndpoint string = cosmos.outputs.endpoint
output webAppName string = appService.outputs.webAppName
output dnsRecords array = [
  {
    type: 'CNAME'
    name: split(customDomain, '.')[0]
    value: staticWebApp.outputs.defaultHostname
    ttl: 3600
  }
]
