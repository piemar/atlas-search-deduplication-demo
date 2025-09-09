# Terraform Configuration for Atlas Search Deduplication Demo

This directory contains Terraform configuration files for automatically provisioning the MongoDB Atlas Search Index used in the customer deduplication demo.

## 📋 Overview

The Terraform template creates an Atlas Search Index that exactly matches the configuration defined in `../search_index_definition.json`, ensuring consistency between manual and infrastructure-as-code deployments.

## 🏗️ Architecture

### Search Index Configuration
- **Index Name**: `dedup_index`
- **Database**: `dedup_demo`  
- **Collection**: `consumers`
- **Dynamic Mapping**: Disabled for controlled indexing
- **Custom Analyzer**: `emailAnalyzer` with `uaxUrlEmail` tokenizer

### Indexed Fields
| Field Name | Type | Analyzer | Purpose |
|------------|------|----------|---------|
| `Email` | string | emailAnalyzer | Primary duplicate detection field |
| `FirstName` | string | standard | Person identification |
| `LastName` | string | standard | Person identification |
| `FormattedPostalAddressDescription` | string | standard | Address-based matching |
| `NormalisedMobile` | string | standard | Standardized mobile numbers |
| `NormalisedPhone` | string | standard | Standardized phone numbers |

## 🚀 Usage

### Prerequisites
1. **MongoDB Atlas Account**: Active Atlas account with project access
2. **API Keys**: Atlas programmatic API keys with project owner permissions
3. **Terraform**: Version >= 0.14 installed

### Environment Setup
```bash
# Set MongoDB Atlas API credentials
export MONGODB_ATLAS_PUBLIC_KEY="your-public-key"
export MONGODB_ATLAS_PRIVATE_KEY="your-private-key"

# Navigate to terraform directory
cd terraform/
```

### Deployment Steps
```bash
# Initialize Terraform and download providers
terraform init

# Review planned changes
terraform plan -var="project_id=YOUR_PROJECT_ID" -var="cluster_name=YOUR_CLUSTER_NAME"

# Apply configuration to create the search index
terraform apply -var="project_id=YOUR_PROJECT_ID" -var="cluster_name=YOUR_CLUSTER_NAME"
```

### Required Variables
- `project_id`: MongoDB Atlas Project ID
- `cluster_name`: Name of the Atlas cluster where the search index will be created

### Example
```bash
terraform apply \
  -var="project_id=507f1f77bcf86cd799439011" \
  -var="cluster_name=Cluster0"
```

## 🔧 Configuration Files

### `providers.tf`
- Defines required Terraform providers (MongoDB Atlas v1.8.0+)
- Configures MongoDB Atlas provider with API key authentication

### `search_index.tf`  
- Main search index resource definition
- **✅ Matches `../search_index_definition.json` exactly**
- Includes comprehensive documentation and field mappings
- Features custom `emailAnalyzer` with `uaxUrlEmail` tokenizer
- Disables dynamic mapping for predictable performance

### `variables.tf`
- Input variable definitions
- Project ID and cluster name parameters

## 📊 Verification

After applying the Terraform configuration, verify the search index was created successfully:

### **1. Terraform Plan Verification**
```bash
# Verify the configuration matches search_index_definition.json
terraform plan -var="project_id=YOUR_PROJECT_ID" -var="cluster_name=YOUR_CLUSTER_NAME"
```

Expected output should show:
- ✅ Custom `emailAnalyzer` with `uaxUrlEmail` tokenizer
- ✅ All 6 fields: Email, FirstName, LastName, FormattedPostalAddressDescription, NormalisedMobile, NormalisedPhone
- ✅ Email field using `emailAnalyzer` for both analyzer and searchAnalyzer
- ✅ `mappings_dynamic = false`

### **2. Atlas UI Verification**
1. Log into MongoDB Atlas
2. Navigate to your cluster → Browse Collections
3. Click on the **Search** tab
4. Verify `dedup_index` exists with correct field mappings

### **3. Application Testing**
```bash
# Navigate back to the main project
cd ../

# Test the search functionality
python3 app.py
```

### **4. Terraform State Inspection**
```bash
# View the created resource details
terraform show

# Check specific resource
terraform state show mongodbatlas_search_index.deduplication_index
```

## 🔄 Maintenance

### Updates
To update the search index configuration:
1. Modify `search_index_definition.json` as needed
2. Update the corresponding Terraform configuration in `search_index.tf`
3. Run `terraform plan` and `terraform apply` to deploy changes

### Cleanup
```bash
# Remove the search index
terraform destroy -var="project_id=YOUR_PROJECT_ID" -var="cluster_name=YOUR_CLUSTER_NAME"
```

## 🔍 Troubleshooting

### Common Issues
- **Authentication Error**: Verify Atlas API keys are set correctly
- **Permission Error**: Ensure API keys have Project Owner permissions
- **Index Already Exists**: Use `terraform import` if the index was created manually

### Validation
```bash
# Validate Terraform configuration
terraform validate

# Format configuration files
terraform fmt
```

## 📚 Related Documentation
- [MongoDB Atlas Search](https://docs.atlas.mongodb.com/atlas-search/)
- [Terraform MongoDB Atlas Provider](https://registry.terraform.io/providers/mongodb/mongodbatlas/latest/docs)
- [Atlas Search Analyzers](https://docs.atlas.mongodb.com/atlas-search/analyzers/)
