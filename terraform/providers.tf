terraform {
  required_version = ">= 0.14"
  required_providers {
    mongodbatlas = {
      source  = "mongodb/mongodbatlas"
      version = "~> 1.8.0"
    }
  }
}

# Configure the MongoDB Atlas Provider
provider "mongodbatlas" {
  # MongoDB Atlas API Keys should be set as environment variables:
  # export MONGODB_ATLAS_PUBLIC_KEY="your-public-key"
  # export MONGODB_ATLAS_PRIVATE_KEY="your-private-key"
}
