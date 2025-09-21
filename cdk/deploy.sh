#!/bin/bash

# MongoDB Atlas CDK Deployment Script
# This script handles the complete deployment process with proper error handling

set -e  # Exit on any error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Function to print colored output
print_status() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check if we're in the CDK directory
if [ ! -f "package.json" ] || [ ! -f "cdk.json" ]; then
    print_error "Please run this script from the CDK directory"
    exit 1
fi

# Check if .env file exists
if [ ! -f ".env" ]; then
    print_error ".env file not found. Please copy .env.example to .env and configure it."
    print_status "Run: cp .env.example .env"
    exit 1
fi

# Load environment variables
print_status "Loading environment variables..."
export $(cat .env | grep -v '#' | xargs)

# Validate required environment variables
required_vars=(
    "MONGODB_ATLAS_PROJECT_ID"
    "MONGODB_ATLAS_ORG_ID"
    "MONGODB_ATLAS_PUBLIC_KEY"
    "MONGODB_ATLAS_PRIVATE_KEY"
    "MONGODB_ATLAS_CLUSTER_NAME"
)

for var in "${required_vars[@]}"; do
    if [ -z "${!var}" ]; then
        print_error "Required environment variable $var is not set"
        exit 1
    fi
done

print_success "Environment variables validated"

# Install dependencies if node_modules doesn't exist
if [ ! -d "node_modules" ]; then
    print_status "Installing dependencies..."
    npm install
    print_success "Dependencies installed"
fi

# Build TypeScript
print_status "Building TypeScript..."
npm run build
print_success "TypeScript compiled successfully"

# Bootstrap CDK if needed (only for first time)
if [ "$1" = "--bootstrap" ]; then
    print_status "Bootstrapping CDK..."
    cdk bootstrap
    print_success "CDK bootstrapped"
fi

# Show what will be deployed
print_status "Previewing deployment changes..."
echo "=========================================="
cdk diff
echo "=========================================="

# Ask for confirmation unless --auto-approve is passed
if [ "$1" != "--auto-approve" ] && [ "$2" != "--auto-approve" ]; then
    echo ""
    read -p "Do you want to proceed with deployment? (y/N): " -n 1 -r
    echo ""
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        print_warning "Deployment cancelled"
        exit 0
    fi
fi

# Deploy stacks
print_status "Deploying MongoDB Atlas infrastructure..."
print_status "This may take 10-20 minutes for cluster creation..."

# Deploy cluster stack first
print_status "Deploying cluster stack..."
cdk deploy "MongoDBAtlas-${MONGODB_ATLAS_CLUSTER_NAME}-Cluster" --require-approval never

print_success "Cluster stack deployed successfully"

# Wait a moment for cluster to initialize
print_status "Waiting for cluster to initialize..."
sleep 30

# Deploy search index stack
print_status "Deploying search index stack..."
cdk deploy "MongoDBAtlas-${MONGODB_ATLAS_CLUSTER_NAME}-Search" --require-approval never

print_success "Search index stack deployed successfully"

# Display outputs
print_status "Deployment completed! Here are your resource details:"
echo "=========================================="
cdk list
echo "=========================================="

print_success "MongoDB Atlas infrastructure is ready!"
print_status "Check the Atlas Dashboard to verify your cluster and search index."
print_status "Connection details are available in the CDK outputs above."

# Provide next steps
echo ""
print_status "Next Steps:"
echo "1. Update your application .env file with the new connection string"
echo "2. Test the connection using your application"
echo "3. Verify the search index is active in Atlas Dashboard"
echo "4. Run your data generation scripts to populate the cluster"

print_warning "Remember: This deployment uses M10 instance size ($57/month)"
print_warning "Don't forget to scale down or delete resources when not needed"
