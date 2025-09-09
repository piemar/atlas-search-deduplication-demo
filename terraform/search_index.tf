# MongoDB Atlas Search Index for Customer Deduplication
# This configuration matches the search_index_definition.json exactly
# to ensure consistency between manual and Terraform-managed deployments.
#
# Key Features:
# - Custom emailAnalyzer with uaxUrlEmail tokenizer for accurate email matching
# - Explicit field mappings for controlled indexing behavior
# - Disabled dynamic mapping for predictable performance
# - Optimized for customer duplicate detection workloads

resource "mongodbatlas_search_index" "deduplication_index" {
  project_id      = var.project_id
  cluster_name    = var.cluster_name
  database        = "dedup_demo"
  collection_name = "consumers"
  name            = "dedup_index"

  # Custom analyzers matching search_index_definition.json
  analyzer = jsonencode([
    {
      charFilters  = []
      name         = "emailAnalyzer"
      tokenFilters = []
      tokenizer = {
        maxTokenLength = 200
        type           = "uaxUrlEmail"
      }
    }
  ])

  # Field mappings exactly matching search_index_definition.json
  mappings_fields = jsonencode({
    Email = {
      analyzer       = "emailAnalyzer"
      searchAnalyzer = "emailAnalyzer"
      type           = "string"
    }
    FirstName = {
      type = "string"
    }
    FormattedPostalAddressDescription = {
      type = "string"
    }
    LastName = {
      type = "string"
    }
    NormalisedMobile = {
      type = "string"
    }
    NormalisedPhone = {
      type = "string"
    }
  })

  # Disable dynamic mapping to match search_index_definition.json
  mappings_dynamic = false
}