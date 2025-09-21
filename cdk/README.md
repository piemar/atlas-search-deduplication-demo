# MongoDB Atlas CDK TypeScript Infrastructure

This CDK TypeScript project creates and manages your MongoDB Atlas cluster and search index infrastructure for the customer deduplication demo.

## 🎯 **Problem Solved**

This CDK setup solves the common issue where infrastructure tools try to create resources that already exist instead of updating them. Key solutions:

1. **Consistent Resource Identification**: Uses stable project IDs and cluster names
2. **Proper State Management**: CDK tracks resource state to enable updates
3. **Idempotent Deployments**: Running `cdk deploy` multiple times safely updates existing resources
4. **Dependency Management**: Ensures search index is created after cluster

## 🏗️ **Architecture**

### Stacks Created
- **MongoDBAtlas-{clusterName}-Cluster**: Atlas cluster, project, database user, and network access
- **MongoDBAtlas-{clusterName}-Search**: Atlas Search index with custom analyzer for email deduplication

### Resources Managed
- MongoDB Atlas Project (if it doesn't exist)
- MongoDB Atlas Cluster (M10 tier with Atlas Search support)
- Database User with appropriate permissions
- Network Access List (IP whitelist)
- Atlas Search Index with email analyzer

## 🚀 **Setup & Deployment**

### Prerequisites

1. **MongoDB Atlas Account**: Active Atlas account with organization access
2. **Atlas API Keys**: Programmatic API keys with organization member permissions
3. **Node.js**: Version 18+ installed
4. **AWS CDK**: Installed globally (`npm install -g aws-cdk`)

### Installation

```bash
# Navigate to CDK directory
cd cdk/

# Install dependencies
npm install

# Copy and configure environment
cp .env.example .env
# Edit .env with your Atlas credentials and project details
```

### Environment Configuration

Edit `.env` file with your Atlas credentials:

```bash
# Required - Get from Atlas Dashboard
MONGODB_ATLAS_PROJECT_ID=your-project-id
MONGODB_ATLAS_ORG_ID=your-org-id
MONGODB_ATLAS_PUBLIC_KEY=your-api-public-key
MONGODB_ATLAS_PRIVATE_KEY=your-api-private-key

# Cluster configuration
MONGODB_ATLAS_CLUSTER_NAME=dedup-demo-cluster
MONGODB_APP_USER_PASSWORD=SecurePassword123!
```

### Deployment Commands

```bash
# Build TypeScript
npm run build

# Preview changes (always run this first!)
npm run diff

# Deploy all stacks
npm run deploy

# Deploy specific stack
cdk deploy MongoDBAtlas-dedup-demo-cluster-Cluster
cdk deploy MongoDBAtlas-dedup-demo-cluster-Search
```

## 🔄 **Updating Existing Resources**

### The Solution to "Cluster Already Exists" Error

This CDK setup handles existing resources correctly:

1. **First Deployment**: Creates new cluster and search index
2. **Subsequent Deployments**: Updates existing resources with new configuration
3. **Configuration Changes**: Modifies cluster settings without recreation

### Safe Update Process

```bash
# 1. Always preview changes first
cdk diff

# 2. Deploy changes
cdk deploy --all

# 3. Verify resources in Atlas Dashboard
```

### Common Update Scenarios

- **Cluster Size Changes**: Modify `instanceSize` in environment variables
- **MongoDB Version**: Update `mongoVersion` for major version upgrades  
- **Search Index Changes**: Modify field mappings in `mongodb-atlas-search-stack.ts`
- **Network Access**: Update IP access lists in cluster stack

## 📊 **Resource Outputs**

After deployment, CDK outputs important connection information:

```bash
# Cluster connection string
MongoDBAtlas-dedup-demo-cluster-Cluster.ClusterConnectionString

# Project and cluster IDs for reference
MongoDBAtlas-dedup-demo-cluster-Cluster.ProjectId
MongoDBAtlas-dedup-demo-cluster-Cluster.ClusterName

# Search index details
MongoDBAtlas-dedup-demo-cluster-Search.SearchIndexId
MongoDBAtlas-dedup-demo-cluster-Search.SearchIndexStatus
```

## 🔧 **Troubleshooting**

### Common Issues & Solutions

1. **"Project not found" Error**
   ```bash
   # Verify project ID in Atlas Dashboard
   # Ensure API keys have correct organization access
   ```

2. **"Cluster already exists" Error**  
   ```bash
   # This is the problem this CDK setup solves!
   # Make sure you're using consistent cluster names
   # CDK will update the existing cluster instead of failing
   ```

3. **Authentication Issues**
   ```bash
   # Verify API keys in .env file
   # Check API key permissions in Atlas
   export MONGODB_ATLAS_PUBLIC_KEY="your-key"
   export MONGODB_ATLAS_PRIVATE_KEY="your-key"
   ```

4. **Search Index Creation Fails**
   ```bash
   # Ensure cluster is M10+ (Atlas Search requirement)
   # Verify cluster is in IDLE state before creating index
   ```

### Debugging Commands

```bash
# Check CDK context and configuration
cdk context

# Validate CDK app syntax
cdk synth

# Check for potential issues
cdk doctor
```

## 🚨 **Security Considerations**

### Production Recommendations

1. **Network Access**: Replace `0.0.0.0/0` with specific IP ranges
2. **Credentials**: Use AWS Secrets Manager for database passwords
3. **Instance Size**: Scale cluster size based on production needs
4. **Backup**: Enable point-in-time recovery for production clusters
5. **Monitoring**: Set up Atlas alerts and monitoring

### Environment Separation

```bash
# Production deployment
MONGODB_ATLAS_CLUSTER_NAME=dedup-prod-cluster
cdk deploy --all --profile production

# Staging deployment  
MONGODB_ATLAS_CLUSTER_NAME=dedup-staging-cluster
cdk deploy --all --profile staging
```

## 📚 **Infrastructure Management**

This CDK TypeScript configuration is the recommended and only supported way to deploy infrastructure for this demo. It provides:

- **Declarative Infrastructure**: Version-controlled, reproducible deployments
- **State Management**: CDK automatically tracks resource state
- **Safe Updates**: Idempotent deployments with proper resource management
- **TypeScript Benefits**: Strong typing and IDE support for infrastructure code

## 🧪 **Testing Deployment**

```bash
# Test connection after deployment
node -e "
const { MongoClient } = require('mongodb');
const uri = 'your-connection-string-from-cdk-output';
MongoClient.connect(uri).then(() => console.log('Connected!')).catch(console.error);
"
```

## 📞 **Support**

For issues with this CDK setup:
1. Check Atlas Dashboard for resource status
2. Review CDK outputs and CloudFormation events
3. Verify API key permissions and project access
4. Consult MongoDB Atlas CDK documentation
