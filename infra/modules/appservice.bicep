// App Service (Linux) hosting the FastAPI Booking_API.
// No secrets and no COSMOS_KEY: the app authenticates to Cosmos with its managed identity.
// CORS is handled by the FastAPI CORSMiddleware (FRONTEND_ORIGINS); the platform CORS blade is left unset.

@description('Name of the web app.')
param webAppName string

@description('Name of the App Service plan.')
param planName string

@description('Azure region.')
param location string

@description('App Service plan SKU name.')
param sku string = 'B1'

@description('Cosmos DB account endpoint.')
param cosmosEndpoint string

@description('Cosmos DB database name.')
param cosmosDatabase string

@description('Comma-separated list of allowed CORS origins.')
param frontendOrigins string

@description('Microsoft Entra tenant id used to validate tokens.')
param entraTenantId string

@description('Microsoft Entra client id (audience) used to validate tokens.')
param entraClientId string

@description('Optional comma-separated list of accepted token issuers (AUTH_ISSUERS).')
param authIssuers string = ''

@description('Optional JWKS URL used to validate token signatures (AUTH_JWKS_URL).')
param authJwksUrl string = ''

@description('Optional comma-separated list of accepted token audiences (AUTH_AUDIENCES).')
param authAudiences string = ''

@description('Optional ACS Email endpoint (ACS_EMAIL_ENDPOINT), used with the managed identity. Empty keeps email off unless set by hand.')
param acsEmailEndpoint string = ''

@description('Optional sender address for booking emails (EMAIL_SENDER), for example noreply@onekarma.ai.')
param emailSender string = ''

@description('Public site base URL used to build manage links in emails (PUBLIC_BASE_URL).')
param publicBaseUrl string = 'https://booking.onekarma.ai'

// Free/Shared tiers do not support Always On.
var alwaysOnSupported = !contains(['F1', 'FREE', 'D1', 'SHARED'], toUpper(sku))

resource plan 'Microsoft.Web/serverfarms@2023-12-01' = {
  name: planName
  location: location
  kind: 'linux'
  sku: {
    name: sku
  }
  properties: {
    reserved: true
  }
}

resource webApp 'Microsoft.Web/sites@2023-12-01' = {
  name: webAppName
  location: location
  kind: 'app,linux'
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.11'
      appCommandLine: 'bash startup.sh'
      alwaysOn: alwaysOnSupported
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      appSettings: [
        { name: 'COSMOS_ENDPOINT', value: cosmosEndpoint }
        { name: 'COSMOS_DATABASE', value: cosmosDatabase }
        { name: 'FRONTEND_ORIGINS', value: frontendOrigins }
        { name: 'ENTRA_TENANT_ID', value: entraTenantId }
        { name: 'ENTRA_CLIENT_ID', value: entraClientId }
        { name: 'AUTH_ISSUERS', value: authIssuers }
        { name: 'AUTH_JWKS_URL', value: authJwksUrl }
        { name: 'AUTH_AUDIENCES', value: authAudiences }
        { name: 'ACS_EMAIL_ENDPOINT', value: acsEmailEndpoint }
        { name: 'EMAIL_SENDER', value: emailSender }
        { name: 'PUBLIC_BASE_URL', value: publicBaseUrl }
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
      ]
    }
  }
}

output webAppName string = webApp.name
output defaultHostname string = webApp.properties.defaultHostName
output principalId string = webApp.identity.principalId
output apiUrl string = 'https://${webApp.properties.defaultHostName}'
