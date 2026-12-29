// Azure Static Web Apps resource for the booking frontend.
// No repository linkage: content is deployed from CI using the deployment token.

@description('Name of the Static Web App.')
param name string

@description('Region for the Static Web App. Static Web Apps is available in a limited set of regions (e.g. westus2, centralus, eastus2, westeurope, eastasia). Default: eastus2.')
param location string = 'eastus2'

@description('Pricing tier.')
@allowed([
  'Free'
  'Standard'
])
param sku string = 'Free'

resource staticSite 'Microsoft.Web/staticSites@2023-01-01' = {
  name: name
  location: location
  sku: {
    name: sku
    tier: sku
  }
  properties: {}
}

output name string = staticSite.name
output defaultHostname string = staticSite.properties.defaultHostname
