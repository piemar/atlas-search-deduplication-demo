# Atlas Search Deduplication API Reference v2.0

## Overview

The Atlas Search Deduplication Platform provides a comprehensive REST API for intelligent customer duplicate detection, designed for enterprise CRM and customer support system integration.

**Base URL**: `http://localhost:6000/api` (development)  
**API Version**: 2.0  
**Content-Type**: `application/json`  
**Authentication**: Not required in demo mode (production deployment requires API keys)

## 🚀 **Core Duplicate Detection**

### POST `/api/search`
**Primary endpoint for duplicate detection using Atlas Search**

Find potential duplicate customer records using intelligent fuzzy matching and similarity scoring.

**Rate Limit**: 20 requests per minute

#### Request Body
```json
{
  "first_name": "John",
  "last_name": "Smith", 
  "email": "john.smith@example.com",
  "phone": "+1-555-123-4567",
  "address": "123 Main St, Anytown, ST 12345",
  "settings": {
    "similarity_threshold": 64,
    "max_results": 10,
    "demo_mode": true
  }
}
```

#### Request Parameters

| **Parameter** | **Type** | **Required** | **Description** |
|---------------|----------|--------------|-----------------|
| `first_name` | string | No | Customer first name |
| `last_name` | string | No | Customer last name |
| `email` | string | No | Email address |
| `phone` | string | No | Phone number (any format) |
| `address` | string | No | Physical address |
| `settings` | object | No | Search configuration overrides |

**Note**: At least one field must be provided.

#### Response Schema
```json
{
  "duplicates": [
    {
      "customer": {
        "id": "507f1f77bcf86cd799439011",
        "first_name": "Jon",
        "last_name": "Smith",
        "email": "john.smith@example.com", 
        "phone": "555-123-4567",
        "address": "123 Main Street, Anytown, ST",
        "record_type": "duplicate",
        "created_at": "2024-01-15T10:30:00Z"
      },
      "similarity_score": 145,
      "search_score": 8.7,
      "confidence_level": {
        "level": "High Confidence",
        "percentage": 90.6,
        "class": "high",
        "icon": "🚨",
        "description": "Very likely duplicate - immediate merge candidate"
      },
      "matched_fields": ["first_name", "last_name", "email"],
      "demo_breakdown": {
        "first_name": {
          "score": 20,
          "max_score": 40,
          "explanation": "Partial match (likely nickname)",
          "match_type": "partial"
        },
        "last_name": {
          "score": 40,
          "max_score": 40,
          "explanation": "Exact match",
          "match_type": "exact"
        },
        "email": {
          "score": 60,
          "max_score": 60,
          "explanation": "Exact email match (strongest identifier)",
          "match_type": "exact"
        }
      }
    }
  ],
  "search_criteria": {
    "first_name": "John",
    "last_name": "Smith",
    "email": "john.smith@example.com"
  },
  "search_time_seconds": 0.034,
  "total_candidates_examined": 1247,
  "results_returned": 1,
  "execution_stats": {
    "atlas_search_time_ms": 28,
    "similarity_scoring_time_ms": 6,
    "total_time_ms": 34,
    "records_per_second": 36729
  },
  "search_metadata": {
    "index_used": "customer_search_index",
    "fuzzy_settings": {
      "first_name_max_edits": 2,
      "email_max_edits": 1
    },
    "boost_weights": {
      "email": 5,
      "first_name": 3,
      "last_name": 3,
      "phone": 2
    }
  }
}
```

#### Response Fields

| **Field** | **Type** | **Description** |
|-----------|----------|-----------------|
| `duplicates[]` | array | Array of potential duplicate records |
| `duplicates[].similarity_score` | integer | Custom similarity score (0-160) |
| `duplicates[].search_score` | float | Atlas Search relevance score |
| `duplicates[].confidence_level` | object | Business confidence assessment |
| `search_time_seconds` | float | Total search execution time |
| `execution_stats` | object | Performance metrics |
| `search_metadata` | object | Search configuration used |

#### Error Responses

**400 Bad Request**
```json
{
  "error": "ValidationError",
  "message": "At least one customer field must be provided", 
  "error_code": "INVALID_INPUT",
  "details": {
    "provided_fields": [],
    "required_minimum": 1
  }
}
```

**503 Service Unavailable**
```json
{
  "error": "DatabaseConnectionError",
  "message": "Atlas Search index not found. Please create the search index.",
  "error_code": "INDEX_NOT_FOUND"
}
```

## 👥 **Customer Management**

### GET `/api/customers/{customer_id}`
**Get customer details by ID**

Retrieve complete customer information including metadata.

**Rate Limit**: 50 requests per minute

#### Path Parameters
| **Parameter** | **Type** | **Description** |
|---------------|----------|-----------------|
| `customer_id` | string | MongoDB ObjectId of the customer |

#### Response
```json
{
  "customer": {
    "id": "507f1f77bcf86cd799439011",
    "first_name": "John",
    "last_name": "Smith",
    "email": "john.smith@example.com",
    "phone": "+1-555-123-4567",
    "address": "123 Main St, Anytown, ST 12345",
    "record_type": "original",
    "created_at": "2024-01-15T10:30:00Z",
    "updated_at": "2024-01-16T14:22:00Z",
    "created_by": "customer_support",
    "updated_by": "system"
  }
}
```

### GET `/api/customers/{customer_id}/duplicates`
**Find duplicates for a specific customer**

Find all potential duplicates for an existing customer record.

**Rate Limit**: 10 requests per minute

#### Query Parameters
| **Parameter** | **Type** | **Description** |
|---------------|----------|-----------------|
| `include_explain` | boolean | Include Atlas Search execution plan |
| `limit` | integer | Maximum results to return (1-50) |

#### Response
Same schema as `/api/search` with additional `source_customer` field containing the original customer data.

### POST `/api/customers/search`
**General customer search (non-duplicate)**

Search for customers without duplicate detection logic.

**Rate Limit**: 30 requests per minute

#### Request Body
```json
{
  "first_name": "John",
  "email": "@company.com",
  "limit": 25
}
```

#### Response
```json
{
  "customers": [
    {
      "id": "507f1f77bcf86cd799439011",
      "first_name": "John",
      "last_name": "Doe",
      "email": "john.doe@company.com"
    }
  ],
  "total": 1,
  "search_criteria": {
    "first_name": "John", 
    "email": "@company.com"
  }
}
```

## 📊 **System Information**

### GET `/api/health`
**Comprehensive health check**

Monitor system health including database connectivity and Atlas Search availability.

#### Response
```json
{
  "overall_status": "healthy",
  "timestamp": 1642258800.123,
  "version": "2.0.0",
  "environment": "development",
  "database": {
    "status": "connected",
    "response_time_ms": 12,
    "total_records": 1250000,
    "atlas_search": {
      "available": true,
      "response_time_ms": 8
    }
  },
  "services": {
    "duplicate_detection": "healthy",
    "similarity_scoring": "healthy",
    "cache": "healthy"
  },
  "system": {
    "memory": {
      "used_percent": 45.2,
      "available_mb": 2048
    },
    "uptime_seconds": 3600
  }
}
```

#### Status Codes
- **200**: System healthy
- **200**: System degraded (partial functionality)
- **503**: System unhealthy

### GET `/api/stats`
**System statistics and metrics**

Retrieve comprehensive system statistics for monitoring and business reporting.

**Rate Limit**: 20 requests per minute

#### Response
```json
{
  "database_stats": {
    "total_records": 1250000,
    "original_records": 1000000,
    "duplicate_records": 250000,
    "duplicate_percentage": 20.0
  },
  "performance_stats": {
    "average_search_time_ms": 45,
    "searches_per_day": 2500,
    "peak_concurrent_users": 150
  },
  "business_impact": {
    "estimated_annual_savings": 125000,
    "data_quality_score": 96.5,
    "duplicate_prevention_rate": 94.2
  },
  "timestamp": 1642258800.123,
  "generated_at": "2024-01-15 10:30:00 UTC"
}
```

## ⚙️ **Configuration & Settings**

### POST `/api/settings/validate`
**Validate search settings**

Validate search configuration before applying.

**Rate Limit**: 30 requests per minute

#### Request Body
```json
{
  "similarity_threshold": 80,
  "search_score_threshold": 2.0,
  "high_confidence_threshold": 75,
  "medium_confidence_threshold": 45,
  "max_results": 15,
  "demo_mode": true
}
```

#### Response
```json
{
  "valid": true,
  "validated_settings": {
    "similarity_threshold": 80,
    "search_score_threshold": 2.0,
    "high_confidence_threshold": 75,
    "medium_confidence_threshold": 45,
    "max_results": 15,
    "demo_mode": true
  },
  "message": "Settings are valid"
}
```

#### Validation Rules

| **Setting** | **Type** | **Range** | **Description** |
|-------------|----------|-----------|-----------------|
| `similarity_threshold` | integer | 0-160 | Minimum similarity score to return results |
| `search_score_threshold` | float | ≥0.0 | Minimum Atlas Search score |
| `high_confidence_threshold` | integer | 0-100 | High confidence percentage threshold |
| `medium_confidence_threshold` | integer | 0-100 | Medium confidence percentage threshold |
| `max_results` | integer | 1-50 | Maximum duplicate results to return |
| `demo_mode` | boolean | - | Enable detailed demo information |

## 🔧 **Advanced Operations**

### POST `/api/execute-query`
**Execute custom Atlas Search aggregation pipeline**

For advanced users: execute custom MongoDB aggregation pipelines with Atlas Search.

**Rate Limit**: 5 requests per minute (restrictive for security)

#### Request Body
```json
{
  "pipeline": [
    {
      "$search": {
        "text": {
          "query": "John",
          "path": "FirstName"
        }
      }
    },
    {
      "$limit": 10
    }
  ],
  "include_explain": true
}
```

#### Response
```json
{
  "success": true,
  "results": [
    {
      "_id": "507f1f77bcf86cd799439011",
      "FirstName": "John",
      "LastName": "Smith",
      "search_score": 8.5
    }
  ],
  "count": 1,
  "metadata": {
    "execution_time": 0.028,
    "atlas_execution_time_ms": 22,
    "total_docs_examined": 547,
    "concurrent_execution": true
  },
  "explain_plan": {
    "note": "Atlas Search does not support traditional MongoDB explain plans",
    "execution_time_ms": 22,
    "docs_examined": 547
  }
}
```

### GET `/api/templates`
**Get template customers for demos**

Retrieve pre-loaded customer examples for consistent demo results.

#### Response
```json
{
  "templates": [
    {
      "_id": "demo_duplicate_1",
      "first_name": "John",
      "last_name": "Smithh",
      "email": "john.smith@email.com",
      "category": "High Confidence Duplicate",
      "description": "Demo duplicate with typos - shows high similarity matches"
    }
  ],
  "count": 3
}
```

## 📈 **Rate Limiting**

All API endpoints are protected by rate limiting to ensure fair usage and prevent abuse.

| **Endpoint** | **Limit** | **Purpose** |
|--------------|-----------|-------------|
| `/api/search` | 20/min | Core duplicate detection |
| `/api/customers/search` | 30/min | General customer search |
| `/api/customers/{id}` | 50/min | Individual customer lookup |
| `/api/customers/{id}/duplicates` | 10/min | Duplicate analysis |
| `/api/stats` | 20/min | System statistics |
| `/api/execute-query` | 5/min | Custom query execution |

### Rate Limit Headers
```http
X-RateLimit-Limit: 20
X-RateLimit-Remaining: 17
X-RateLimit-Reset: 1642259100
Retry-After: 60
```

### Rate Limit Exceeded Response
```json
{
  "error": "RateLimitExceeded",
  "message": "Rate limit exceeded. Limit: 20 per minute",
  "retry_after": 45,
  "error_code": "RATE_LIMIT_EXCEEDED"
}
```

## 🔐 **Error Handling**

The API uses consistent error response formats with appropriate HTTP status codes.

### Common Error Response Format
```json
{
  "error": "ErrorType",
  "message": "Human-readable error description",
  "error_code": "MACHINE_READABLE_CODE",
  "timestamp": 1642258800,
  "request_id": "req_123456789",
  "details": {
    "field": "Additional error context"
  }
}
```

### HTTP Status Codes

| **Code** | **Description** | **Common Causes** |
|----------|-----------------|-------------------|
| `200` | Success | Request completed successfully |
| `400` | Bad Request | Invalid input data, missing required fields |
| `404` | Not Found | Customer ID not found |
| `429` | Too Many Requests | Rate limit exceeded |
| `500` | Internal Server Error | Unexpected server error |
| `503` | Service Unavailable | Database connection issues, Atlas Search unavailable |

### Error Types

| **Error Type** | **Description** | **HTTP Code** |
|----------------|-----------------|---------------|
| `ValidationError` | Invalid input data | 400 |
| `CustomerNotFound` | Customer ID does not exist | 404 |
| `DatabaseConnectionError` | Database connectivity issues | 503 |
| `AtlasSearchError` | Atlas Search index or query issues | 503 |
| `RateLimitExceeded` | Request rate limit exceeded | 429 |
| `InternalServerError` | Unexpected server error | 500 |

## 📝 **Integration Examples**

### Python Integration
```python
import requests
import json

# Configure API client
BASE_URL = "http://localhost:6000/api"
headers = {"Content-Type": "application/json"}

# Search for duplicates
def find_duplicates(customer_data):
    response = requests.post(
        f"{BASE_URL}/search",
        headers=headers,
        json=customer_data
    )
    
    if response.status_code == 200:
        return response.json()["duplicates"]
    else:
        error = response.json()
        print(f"Error: {error['message']}")
        return None

# Example usage
customer = {
    "first_name": "John",
    "last_name": "Smith", 
    "email": "john.smith@example.com"
}

duplicates = find_duplicates(customer)
for dup in duplicates:
    print(f"Found duplicate: {dup['customer']['first_name']} {dup['customer']['last_name']}")
    print(f"Confidence: {dup['confidence_level']['level']} ({dup['similarity_score']}/160)")
```

### JavaScript Integration
```javascript
// Modern JavaScript with async/await
class DuplicationAPI {
    constructor(baseUrl = 'http://localhost:6000/api') {
        this.baseUrl = baseUrl;
    }

    async searchDuplicates(customerData) {
        try {
            const response = await fetch(`${this.baseUrl}/search`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify(customerData)
            });

            if (!response.ok) {
                const error = await response.json();
                throw new Error(error.message);
            }

            return await response.json();
        } catch (error) {
            console.error('Duplicate search failed:', error.message);
            throw error;
        }
    }
}

// Example usage
const api = new DuplicationAPI();

const customer = {
    first_name: "John",
    last_name: "Smith",
    email: "john.smith@example.com"
};

api.searchDuplicates(customer)
    .then(result => {
        console.log(`Found ${result.duplicates.length} potential duplicates`);
        result.duplicates.forEach(dup => {
            console.log(`- ${dup.customer.first_name} ${dup.customer.last_name} (${dup.confidence_level.level})`);
        });
    })
    .catch(error => {
        console.error('Search failed:', error);
    });
```

### cURL Examples
```bash
# Basic duplicate search
curl -X POST http://localhost:6000/api/search \
  -H "Content-Type: application/json" \
  -d '{
    "first_name": "John",
    "last_name": "Smith",
    "email": "john.smith@example.com"
  }'

# Search with custom settings
curl -X POST http://localhost:6000/api/search \
  -H "Content-Type: application/json" \
  -d '{
    "first_name": "John",
    "settings": {
      "similarity_threshold": 80,
      "max_results": 5,
      "demo_mode": true
    }
  }'

# Get customer by ID
curl -X GET http://localhost:6000/api/customers/507f1f77bcf86cd799439011

# Health check
curl -X GET http://localhost:6000/api/health

# System statistics
curl -X GET http://localhost:6000/api/stats
```

## 🚀 **Performance Optimization**

### Best Practices
1. **Use specific search criteria** - Provide as many fields as possible for better accuracy
2. **Set appropriate limits** - Use `max_results` to control response size
3. **Cache results** - Implement client-side caching for frequently accessed customers
4. **Monitor rate limits** - Respect rate limits to avoid throttling
5. **Handle errors gracefully** - Implement retry logic with exponential backoff

### Performance Metrics
- **Average Response Time**: 35-80ms for typical searches
- **Throughput**: 2,000+ requests/second with proper connection pooling
- **Concurrent Users**: 500+ simultaneous API clients supported
- **Large Dataset Performance**: <100ms search time for 10M+ records

---

## 📚 **Additional Resources**

- **[Architecture Guide](ATLAS_SEARCH_ARCHITECTURE.md)** - Technical implementation details
- **[Deployment Guide](DEPLOYMENT_GUIDE.md)** - Production deployment instructions
- **[Performance Tuning](performance-guide.md)** - Optimization best practices
- **[Security Guide](SECURITY.md)** - Security configuration and best practices

---

**API Version**: 2.0.0  
**Last Updated**: January 2025  
**Status**: Production Ready
