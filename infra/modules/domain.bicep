// Binds a custom domain to an existing Static Web App.
// Deploy only after the DNS CNAME (e.g. booking -> <swa default hostname>) resolves.
// Static Web Apps issues and renews a free managed certificate (Requirement 6.1).

@description('Name of the existing Static Web App.')
param staticSiteName string

@description('Custom domain to bind.')
param customDomain string = 'booking.onekarma.ai'

resource staticSite 'Microsoft.Web/staticSites@2023-01-01' existing = {
  name: staticSiteName
}

// Validation method:
//  - 'cname-delegation' (used here): ownership is proven by the CNAME pointing at the
//    Static Web App default hostname. Suitable for subdomains.
//  - Alternative 'dns-txt-token': use when the CNAME cannot be created before binding.
//    Set validationMethod to 'dns-txt-token', deploy once to obtain the token
//    (or run `az staticwebapp hostname set --validation-method dns-txt-token`),
//    add the returned TXT record, then create the CNAME.
resource domain 'Microsoft.Web/staticSites/customDomains@2023-01-01' = {
  parent: staticSite
  name: customDomain
  properties: {
    validationMethod: 'cname-delegation'
  }
}

output customDomainName string = domain.name
