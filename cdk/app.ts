#!/usr/bin/env node
import 'source-map-support/register';
import * as cdk from 'aws-cdk-lib';
import { MongoDBAtlasClusterStack } from './lib/mongodb-atlas-cluster-stack';
import { MongoDBAtlasSearchStack } from './lib/mongodb-atlas-search-stack';

const app = new cdk.App();

// Load configuration from context or environment variables
const projectId = app.node.tryGetContext('projectId') || process.env.MONGODB_ATLAS_PROJECT_ID;
const clusterName = app.node.tryGetContext('clusterName') || process.env.MONGODB_ATLAS_CLUSTER_NAME || 'dedup-demo-cluster';
const region = app.node.tryGetContext('region') || process.env.AWS_REGION || 'US_EAST_1';
const instanceSize = app.node.tryGetContext('instanceSize') || process.env.MONGODB_INSTANCE_SIZE || 'M10';
const mongoVersion = app.node.tryGetContext('mongoVersion') || process.env.MONGODB_VERSION || '7.0';

// Validate required parameters
if (!projectId) {
  throw new Error('MongoDB Atlas Project ID is required. Set MONGODB_ATLAS_PROJECT_ID environment variable or pass as context.');
}

// Define stack names with consistent naming for updates
const clusterStackName = `MongoDBAtlas-${clusterName}-Cluster`;
const searchStackName = `MongoDBAtlas-${clusterName}-Search`;

// Create MongoDB Atlas Cluster Stack
const clusterStack = new MongoDBAtlasClusterStack(app, clusterStackName, {
  projectId,
  clusterName,
  region,
  instanceSize,
  mongoDBMajorVersion: mongoVersion,
  
  // Stack configuration
  env: {
    account: process.env.CDK_DEFAULT_ACCOUNT,
    region: process.env.CDK_DEFAULT_REGION || 'us-east-1',
  },
  
  // Add tags for resource management
  tags: {
    Project: 'AtlasSearchDeduplication',
    Environment: 'Development',
    ManagedBy: 'CDK',
    Owner: 'ElectroluxTeam',
  },
});

// Create MongoDB Atlas Search Index Stack (depends on cluster)
const searchStack = new MongoDBAtlasSearchStack(app, searchStackName, {
  projectId,
  clusterName,
  databaseName: 'dedup_demo',
  collectionName: 'consumers',
  
  // Stack configuration
  env: {
    account: process.env.CDK_DEFAULT_ACCOUNT,
    region: process.env.CDK_DEFAULT_REGION || 'us-east-1',
  },
  
  // Add tags for resource management
  tags: {
    Project: 'AtlasSearchDeduplication',
    Environment: 'Development',
    ManagedBy: 'CDK',
    Owner: 'ElectroluxTeam',
  },
});

// Ensure search stack is deployed after cluster stack
searchStack.addDependency(clusterStack);

// Add metadata to the app
app.node.setContext('version', '1.0.0');
app.node.setContext('description', 'MongoDB Atlas infrastructure for customer deduplication demo');
