using './main.bicep'

param namePrefix = 'onekarma-booking'
param customDomain = 'booking.onekarma.ai'
param bindCustomDomain = false
// Optional: region for App Service (defaults to location). Example: param apiLocation = 'canadaeast'
param swaLocation = 'eastus2'
param appServiceSku = 'B1'

// Override at deploy time, e.g. -p entraTenantId=<guid> entraClientId=<guid>
param entraTenantId = ''
param entraClientId = ''

// Optional token validation settings (AUTH_ISSUERS, AUTH_JWKS_URL, AUTH_AUDIENCES).
// See docs/DEPLOYMENT.md section 10 for the values to use.
param authIssuers = ''
param authJwksUrl = ''
param authAudiences = ''

// Optional booking email settings (EMAIL_SENDER, ACS_EMAIL_ENDPOINT).
// See docs/DEPLOYMENT.md section 11. The connection string is never set here.
param acsEmailEndpoint = ''
param emailSender = ''

// Public site base URL for manage links in emails (PUBLIC_BASE_URL).
// See docs/DEPLOYMENT.md section 11.5.
param publicBaseUrl = 'https://booking.onekarma.ai'
