// Cosmos DB for NoSQL: account, database and containers for the booking backend.
// Keep the container list in sync with backend/app/repo/specs.py (CONTAINER_SPECS).

@description('Cosmos DB account name (3-44 chars, lowercase letters, digits, hyphens).')
@minLength(3)
@maxLength(44)
param accountName string

@description('Azure region.')
param location string = resourceGroup().location

@description('SQL database name.')
param databaseName string = 'booking'

@description('Disable key-based auth so only Entra ID / managed identity can access the data plane.')
param disableLocalAuth bool = true

@description('Use the serverless capacity mode (cost-friendly default).')
param enableServerless bool = true

@description('Resource tags.')
param tags object = {}

var partitionKeyPath = '/tenant_id'

// Mirrors CONTAINER_SPECS. Each inner array of uniqueKeys is one unique key (a set of paths).
var containers = [
  {
    name: 'tenants'
    uniqueKeys: [
      { paths: [ '/tenant_slug' ] }
    ]
  }
  {
    name: 'users'
    uniqueKeys: [
      { paths: [ '/oid' ] }
      { paths: [ '/email' ] }
    ]
  }
  {
    name: 'services'
    uniqueKeys: []
  }
  {
    name: 'bookings'
    uniqueKeys: []
  }
  {
    name: 'availability'
    uniqueKeys: []
  }
  {
    name: 'slot_claims'
    uniqueKeys: []
  }
  {
    name: 'registry'
    uniqueKeys: []
  }
]

resource account 'Microsoft.DocumentDB/databaseAccounts@2024-05-15' = {
  name: accountName
  location: location
  kind: 'GlobalDocumentDB'
  tags: tags
  properties: {
    databaseAccountOfferType: 'Standard'
    disableLocalAuth: disableLocalAuth
    consistencyPolicy: {
      defaultConsistencyLevel: 'Session'
    }
    locations: [
      {
        locationName: location
        failoverPriority: 0
        isZoneRedundant: false
      }
    ]
    capabilities: enableServerless ? [
      { name: 'EnableServerless' }
    ] : []
  }
}

resource database 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases@2024-05-15' = {
  parent: account
  name: databaseName
  properties: {
    resource: {
      id: databaseName
    }
  }
}

resource containerResources 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2024-05-15' = [for c in containers: {
  parent: database
  name: c.name
  properties: {
    resource: {
      id: c.name
      partitionKey: {
        paths: [ partitionKeyPath ]
        kind: 'Hash'
        version: 2
      }
      uniqueKeyPolicy: {
        uniqueKeys: c.uniqueKeys
      }
    }
  }
}]

output accountName string = account.name
output endpoint string = account.properties.documentEndpoint
output accountId string = account.id
output databaseName string = database.name
