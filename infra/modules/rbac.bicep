// Grants the web app's managed identity data-plane access to Cosmos DB (no keys).

@description('Name of the existing Cosmos DB account.')
param cosmosAccountName string

@description('Object (principal) id of the identity that receives access, e.g. the web app system-assigned identity.')
param principalId string

// Built-in role: Cosmos DB Built-in Data Contributor
var dataContributorRoleId = '00000000-0000-0000-0000-000000000002'

resource cosmos 'Microsoft.DocumentDB/databaseAccounts@2024-05-15' existing = {
  name: cosmosAccountName
}

resource roleAssignment 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2024-05-15' = {
  parent: cosmos
  name: guid(cosmos.id, principalId, dataContributorRoleId)
  properties: {
    roleDefinitionId: '${cosmos.id}/sqlRoleDefinitions/${dataContributorRoleId}'
    principalId: principalId
    scope: cosmos.id
  }
}

output roleAssignmentId string = roleAssignment.id
