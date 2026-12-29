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
