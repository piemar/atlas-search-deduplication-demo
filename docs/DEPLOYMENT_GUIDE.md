# Production Deployment Guide - Atlas Search Deduplication v2.0

## 🚀 **Overview**

This guide provides step-by-step instructions for deploying the **refactored** Atlas Search Deduplication application in production environments. The refactored architecture provides enterprise-ready features including modular design, dependency injection, comprehensive error handling, and production-grade security.

## 🏗️ **Architecture Choice**

**✅ RECOMMENDED: Use Refactored Architecture (`refactored_app.py`)**
- Modular design with separation of concerns
- Enterprise security with secrets management
- Connection pooling and performance optimization
- Comprehensive error handling and logging
- Full test coverage with unit and integration tests

**❌ NOT RECOMMENDED: Legacy Monolithic (`app.py`)**
- Single 2,333-line file (maintenance nightmare)
- Global state variables (scaling issues)
- Basic error handling (production risks)
- Limited security features (compliance concerns)

## 📋 **Prerequisites**

### **Infrastructure Requirements**
- **Python**: 3.9+ (recommended: 3.11)
- **MongoDB Atlas**: M10+ tier cluster with Atlas Search enabled
- **Redis**: For caching and rate limiting (highly recommended)
- **SSL Certificate**: For HTTPS in production
- **Load Balancer**: For high availability (optional)

### **Environment Setup**
- **OS**: Linux (Ubuntu 20.04+ / CentOS 8+ / RHEL 8+)
- **RAM**: 2GB minimum, 4GB+ recommended per instance
- **CPU**: 2+ cores recommended
- **Storage**: 10GB+ available space
- **Network**: Outbound HTTPS (443) and MongoDB (27017) access

## 🔧 **Installation Steps**

### **1. Server Preparation**

```bash
# Update system packages
sudo apt update && sudo apt upgrade -y

# Install Python 3.11 and dependencies
sudo apt install -y python3.11 python3.11-venv python3.11-dev \
                    build-essential libssl-dev libffi-dev \
                    nginx supervisor redis-server git

# Create application user
sudo useradd -m -s /bin/bash atlasapp
sudo usermod -aG sudo atlasapp
```

### **2. Application Deployment**

```bash
# Switch to application user
sudo su - atlasapp

# Clone or upload application
git clone <repository-url> atlas-search-deduplication
cd atlas-search-deduplication

# Checkout stable branch (refactored version)
git checkout python_refactor

# Create virtual environment
python3.11 -m venv venv
source venv/bin/activate

# Install dependencies
pip install --upgrade pip
pip install -r requirements-refactored.txt

# Verify installation
python -c "from src.app.main import create_app; print('✅ Installation successful')"
```

### **3. Configuration Management**

#### **Production Environment File**
```bash
# Create production environment file
cp env.example .env.production

# Edit with production values
nano .env.production
```

```bash
# .env.production
FLASK_ENV=production
FLASK_SECRET_KEY=your-super-secure-production-key-min-32-chars

# MongoDB Atlas Configuration
MONGODB_URI=mongodb+srv://prod-user:secure-password@cluster.mongodb.net/?retryWrites=true&w=majority
DB_NAME=atlas_dedup_prod
COLLECTION_NAME=customers

# Application Configuration
PORT=8000
HOST=0.0.0.0

# Redis Configuration (recommended for production)
REDIS_URL=redis://localhost:6379/0
CACHE_TYPE=RedisCache
CACHE_DEFAULT_TIMEOUT=600
CACHE_THRESHOLD=1000

# Security Settings
LOG_LEVEL=WARNING
ENABLE_SYSLOG=true

# Performance Settings
NUM_RECORDS=1000000
BATCH_SIZE=5000
```

#### **Secrets Management (AWS)**
```bash
# For AWS deployments, use AWS Secrets Manager
aws secretsmanager create-secret \
    --name "atlas-dedup/prod/mongodb-uri" \
    --description "MongoDB connection string for Atlas Dedup" \
    --secret-string "mongodb+srv://..."

aws secretsmanager create-secret \
    --name "atlas-dedup/prod/flask-secret" \
    --description "Flask secret key" \
    --secret-string "your-super-secure-key"

# Update production config to use secrets manager
# (implement in src/config/production.py)
```

### **4. Database Setup**

#### **MongoDB Atlas Search Index**
```bash
# Create Atlas Search index using provided definition
curl -X POST "https://cloud.mongodb.com/api/atlas/v1.0/groups/${PROJECT_ID}/clusters/${CLUSTER_NAME}/fts/indexes" \
  -u "${ATLAS_PUBLIC_KEY}:${ATLAS_PRIVATE_KEY}" \
  -H "Content-Type: application/json" \
  --data @search_index_definition.json
```

#### **Test Database Connection**
```bash
# Activate environment
source venv/bin/activate
export $(cat .env.production | xargs)

# Test connection using refactored architecture
python -c "
from src.services.database import DatabaseService
from src.config.production import ProductionConfig

config = ProductionConfig()
db_service = DatabaseService(config)

if db_service.connect():
    success, message = db_service.test_connection()
    print(f'✅ Connection test: {\"SUCCESS\" if success else \"FAILED\"} - {message}')
else:
    print('❌ Failed to establish database connection')
"
```

## 🐳 **Docker Deployment (Recommended)**

### **Dockerfile**
```dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install Python dependencies
COPY requirements-refactored.txt .
RUN pip install --no-cache-dir -r requirements-refactored.txt

# Create non-root user
RUN groupadd -r appuser && useradd -r -g appuser appuser

# Copy application code
COPY --chown=appuser:appuser . .

# Switch to non-root user
USER appuser

# Health check using refactored app health endpoint
HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
  CMD curl -f http://localhost:8000/api/health || exit 1

EXPOSE 8000

# Use refactored application entry point
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "4", "--timeout", "120", "src.app.main:create_production_app()"]
```

### **Docker Compose (Production)**
```yaml
version: '3.8'

services:
  app:
    build: .
    ports:
      - "8000:8000"
    environment:
      - FLASK_ENV=production
      - MONGODB_URI=${MONGODB_URI}
      - REDIS_URL=redis://redis:6379/0
      - FLASK_SECRET_KEY=${FLASK_SECRET_KEY}
    depends_on:
      - redis
    deploy:
      replicas: 3
      resources:
        limits:
          memory: 1G
        reservations:
          memory: 512M
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/api/health"]
      interval: 30s
      timeout: 10s
      retries: 3

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    volumes:
      - redis_data:/data
    command: redis-server --appendonly yes --maxmemory 256mb --maxmemory-policy allkeys-lru
    restart: unless-stopped

  nginx:
    image: nginx:alpine
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./nginx.conf:/etc/nginx/nginx.conf
      - ./ssl:/etc/nginx/ssl
    depends_on:
      - app
    restart: unless-stopped

volumes:
  redis_data:
```

### **Build and Deploy**
```bash
# Build image for refactored application
docker build -t atlas-dedup:2.0.0 .

# Deploy with Docker Compose
docker-compose -f docker-compose.prod.yml up -d

# Verify deployment
docker-compose logs app
curl -f http://localhost:8000/api/health
```

## ⚙️ **System Service Setup**

### **Systemd Service (Refactored App)**
```bash
# Create service file
sudo nano /etc/systemd/system/atlas-dedup.service
```

```ini
[Unit]
Description=Atlas Search Deduplication Application v2.0 (Refactored)
After=network.target

[Service]
Type=exec
User=atlasapp
Group=atlasapp
WorkingDirectory=/home/atlasapp/atlas-search-deduplication
Environment=PATH=/home/atlasapp/atlas-search-deduplication/venv/bin
EnvironmentFile=/home/atlasapp/atlas-search-deduplication/.env.production

# Use refactored application factory
ExecStart=/home/atlasapp/atlas-search-deduplication/venv/bin/gunicorn \
    --bind 0.0.0.0:8000 \
    --workers 4 \
    --timeout 120 \
    --worker-class sync \
    --max-requests 1000 \
    --preload-app \
    "src.app.main:create_production_app()"

ExecReload=/bin/kill -s HUP $MAINPID
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

### **Enable and Start Service**
```bash
# Reload systemd and enable service
sudo systemctl daemon-reload
sudo systemctl enable atlas-dedup
sudo systemctl start atlas-dedup

# Check status
sudo systemctl status atlas-dedup
sudo journalctl -u atlas-dedup -f
```

## 🔒 **Security Configuration**

### **Nginx Reverse Proxy**
```nginx
# /etc/nginx/sites-available/atlas-dedup
upstream atlas_app {
    server 127.0.0.1:8000;
    # Add multiple servers for load balancing
    # server 127.0.0.1:8001;
    # server 127.0.0.1:8002;
}

server {
    listen 80;
    server_name your-domain.com;
    return 301 https://$server_name$request_uri;
}

server {
    listen 443 ssl http2;
    server_name your-domain.com;

    ssl_certificate /etc/ssl/certs/your-domain.crt;
    ssl_certificate_key /etc/ssl/private/your-domain.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256;

    # Security headers
    add_header X-Content-Type-Options nosniff;
    add_header X-Frame-Options DENY;
    add_header X-XSS-Protection "1; mode=block";
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains";
    add_header Referrer-Policy "strict-origin-when-cross-origin";

    # Rate limiting zones
    limit_req_zone $binary_remote_addr zone=api:10m rate=20r/s;
    limit_req_zone $binary_remote_addr zone=search:10m rate=10r/s;
    
    # API endpoints with enhanced rate limiting
    location /api/search {
        limit_req zone=search burst=5 nodelay;
        proxy_pass http://atlas_app;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /api/ {
        limit_req zone=api burst=10 nodelay;
        proxy_pass http://atlas_app;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location / {
        proxy_pass http://atlas_app;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        # Timeout settings
        proxy_connect_timeout 60s;
        proxy_send_timeout 60s;
        proxy_read_timeout 60s;
    }

    # Health check endpoint (no rate limiting)
    location /api/health {
        proxy_pass http://atlas_app;
        proxy_set_header Host $host;
        access_log off;
    }
}
```

### **Firewall Configuration**
```bash
# Configure UFW firewall
sudo ufw enable
sudo ufw allow ssh
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw deny 8000/tcp  # Block direct access to app
sudo ufw allow from 10.0.0.0/8 to any port 6379  # Redis (internal network only)
sudo ufw status
```

## 📊 **Monitoring Setup**

### **Log Configuration**
```bash
# Configure log rotation for refactored app
sudo nano /etc/logrotate.d/atlas-dedup
```

```
/home/atlasapp/atlas-search-deduplication/logs/*.log {
    daily
    missingok
    rotate 30
    compress
    delaycompress
    notifempty
    copytruncate
    create 644 atlasapp atlasapp
}

# Application-specific logs from refactored architecture
/home/atlasapp/atlas-search-deduplication/logs/atlas_search.log
/home/atlasapp/atlas-search-deduplication/logs/atlas_search_errors.log
{
    daily
    missingok
    rotate 7
    compress
    delaycompress
    notifempty
    copytruncate
    create 644 atlasapp atlasapp
    postrotate
        systemctl reload atlas-dedup
    endscript
}
```

### **Health Check Monitoring**
```bash
# Create comprehensive health check script
cat > /home/atlasapp/health-check.sh << 'EOF'
#!/bin/bash

HEALTH_URL="http://localhost:8000/api/health"
RESPONSE=$(curl -s $HEALTH_URL)
STATUS_CODE=$(curl -s -o /dev/null -w "%{http_code}" $HEALTH_URL)

if [ $STATUS_CODE -ne 200 ]; then
    echo "❌ Health check failed with status: $STATUS_CODE"
    # Send alert to monitoring system
    # logger -p user.error "Atlas Dedup health check failed: HTTP $STATUS_CODE"
    exit 1
else
    # Parse JSON response for detailed health info
    OVERALL_STATUS=$(echo "$RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin)['overall_status'])")
    
    if [ "$OVERALL_STATUS" = "healthy" ]; then
        echo "✅ Health check passed - System healthy"
        exit 0
    elif [ "$OVERALL_STATUS" = "degraded" ]; then
        echo "⚠️ Health check passed - System degraded"
        # logger -p user.warning "Atlas Dedup system degraded"
        exit 0
    else
        echo "❌ Health check failed - System unhealthy"
        # logger -p user.error "Atlas Dedup system unhealthy"
        exit 1
    fi
fi
EOF

chmod +x /home/atlasapp/health-check.sh

# Add to crontab for monitoring
echo "*/2 * * * * /home/atlasapp/health-check.sh >> /var/log/atlas-health.log 2>&1" | crontab -
```

### **Application Performance Monitoring**
```bash
# Install and configure APM (optional)
# Example: DataDog agent
DD_AGENT_MAJOR_VERSION=7 DD_API_KEY=your-datadog-key bash -c "$(curl -L https://s3.amazonaws.com/dd-agent/scripts/install_script.sh)"

# Configure application to send metrics
# (requires datadog integration in src/utils/logging.py)
```

## 🔄 **Deployment Process**

### **Blue-Green Deployment Script**
```bash
#!/bin/bash
# deploy-refactored.sh

set -e

APP_DIR="/home/atlasapp/atlas-search-deduplication"
BACKUP_DIR="/home/atlasapp/atlas-backup-$(date +%Y%m%d-%H%M%S)"
SERVICE_NAME="atlas-dedup"

echo "🚀 Starting deployment of refactored Atlas Deduplication v2.0..."

# 1. Create backup
echo "📦 Creating backup..."
cp -r $APP_DIR $BACKUP_DIR
echo "✅ Backup created at $BACKUP_DIR"

# 2. Pull latest code (refactored branch)
echo "⬇️ Pulling latest code..."
cd $APP_DIR
git fetch origin
git checkout python_refactor
git pull origin python_refactor

# 3. Install/update dependencies
echo "📦 Installing dependencies..."
source venv/bin/activate
pip install -r requirements-refactored.txt

# 4. Run tests
echo "🧪 Running test suite..."
pytest tests/ -v --tb=short
if [ $? -ne 0 ]; then
    echo "❌ Tests failed, aborting deployment"
    exit 1
fi

# 5. Validate configuration
echo "⚙️ Validating configuration..."
python -c "
from src.config.production import ProductionConfig
from src.services.database import DatabaseService

try:
    config = ProductionConfig()
    db_service = DatabaseService(config)
    success, message = db_service.test_connection()
    if not success:
        print(f'❌ Database connection failed: {message}')
        exit(1)
    print('✅ Configuration validation passed')
except Exception as e:
    print(f'❌ Configuration validation failed: {e}')
    exit(1)
"

# 6. Restart service
echo "🔄 Restarting service..."
sudo systemctl restart $SERVICE_NAME
sleep 10

# 7. Health check
echo "🏥 Running health check..."
if ! /home/atlasapp/health-check.sh; then
    echo "❌ Health check failed, rolling back..."
    sudo systemctl stop $SERVICE_NAME
    rm -rf $APP_DIR
    mv $BACKUP_DIR $APP_DIR
    sudo systemctl start $SERVICE_NAME
    echo "🔙 Rollback completed"
    exit 1
fi

echo "✅ Deployment successful!"
echo "🎉 Atlas Search Deduplication v2.0 (Refactored) is now running"

# Cleanup old backups (keep last 5)
find /home/atlasapp/atlas-backup-* -maxdepth 0 -type d | sort | head -n -5 | xargs rm -rf
```

## 🚨 **Troubleshooting**

### **Common Issues**

**1. Import/Module Errors**
```bash
# If you get import errors, ensure PYTHONPATH is set correctly
export PYTHONPATH="/home/atlasapp/atlas-search-deduplication:$PYTHONPATH"

# Or add to service file:
Environment=PYTHONPATH=/home/atlasapp/atlas-search-deduplication
```

**2. Database Connection Issues**
```bash
# Test database connectivity with refactored service
python -c "
from src.services.database import DatabaseService
from src.config.production import ProductionConfig

config = ProductionConfig()
db_service = DatabaseService(config)

try:
    if db_service.connect():
        print('✅ Database connection successful')
        success, message = db_service.test_connection()
        print(f'Atlas Search test: {message}')
    else:
        print('❌ Database connection failed')
except Exception as e:
    print(f'❌ Error: {e}')
"
```

**3. Performance Issues**
```bash
# Monitor application performance
htop
free -h

# Check database query performance
tail -f logs/atlas_search.log | grep "execution_time"

# Monitor Redis cache
redis-cli info memory
```

### **Log Analysis**
```bash
# Application logs (structured JSON format from refactored app)
tail -f logs/atlas_search.log | jq '.'

# Error logs
tail -f logs/atlas_search_errors.log

# System service logs
sudo journalctl -u atlas-dedup -f --no-pager

# Nginx logs
sudo tail -f /var/log/nginx/access.log
sudo tail -f /var/log/nginx/error.log
```

## ✅ **Post-Deployment Validation**

### **Automated Validation Script**
```bash
#!/bin/bash
# validate-deployment.sh

echo "🔍 Validating Atlas Search Deduplication v2.0 deployment..."

# 1. Health check
echo "1. Health check..."
curl -f http://localhost:8000/api/health > /dev/null
if [ $? -eq 0 ]; then
    echo "✅ Health check passed"
else
    echo "❌ Health check failed"
    exit 1
fi

# 2. API functionality test
echo "2. API functionality test..."
SEARCH_RESPONSE=$(curl -s -X POST http://localhost:8000/api/search \
  -H "Content-Type: application/json" \
  -d '{"first_name": "John", "last_name": "Smith"}')

if echo "$SEARCH_RESPONSE" | grep -q "duplicates"; then
    echo "✅ API search functionality working"
else
    echo "❌ API search functionality failed"
    exit 1
fi

# 3. Database connectivity
echo "3. Database connectivity test..."
python3 -c "
from src.services.database import DatabaseService
from src.config.production import ProductionConfig

config = ProductionConfig()
db_service = DatabaseService(config)
success, message = db_service.test_connection()
if success:
    print('✅ Database connectivity verified')
else:
    print('❌ Database connectivity failed:', message)
    exit(1)
"

# 4. Performance test
echo "4. Basic performance test..."
RESPONSE_TIME=$(curl -o /dev/null -s -w "%{time_total}" http://localhost:8000/)
if (( $(echo "$RESPONSE_TIME < 2.0" | bc -l) )); then
    echo "✅ Response time acceptable: ${RESPONSE_TIME}s"
else
    echo "⚠️ Response time slow: ${RESPONSE_TIME}s"
fi

echo "🎉 Deployment validation completed successfully!"
```

## 📈 **Performance Optimization**

### **Production Gunicorn Configuration**
```python
# gunicorn.conf.py
import multiprocessing

bind = "0.0.0.0:8000"
workers = min(multiprocessing.cpu_count() * 2 + 1, 8)
worker_class = "sync"
worker_connections = 1000
max_requests = 1000
max_requests_jitter = 100
preload_app = True
timeout = 120
keepalive = 2
user = "atlasapp"
group = "atlasapp"

# Logging
accesslog = "logs/gunicorn_access.log"
errorlog = "logs/gunicorn_error.log"
loglevel = "warning"

# Process naming
proc_name = "atlas-dedup-v2"
```

### **Database Performance Tuning**
```python
# src/config/production.py - Enhanced connection settings
class ProductionConfig(Config):
    @property
    def MONGODB_CONNECTION_OPTIONS(self):
        return {
            'maxPoolSize': 100,        # Increased for production load
            'minPoolSize': 10,
            'maxIdleTimeMS': 30000,
            'waitQueueTimeoutMS': 10000,
            'serverSelectionTimeoutMS': 5000,
            'retryWrites': True,
            'retryReads': True,
            'w': 'majority',
            'readPreference': 'primaryPreferred'
        }
```

---

## 🎯 **Final Checklist**

**Pre-Deployment:**
- [ ] Refactored application tested in staging environment
- [ ] MongoDB Atlas Search index created and verified
- [ ] SSL certificates installed and configured
- [ ] Environment variables configured with production values
- [ ] Secrets properly secured (not in version control)
- [ ] Load balancer configured (if applicable)

**Post-Deployment:**
- [ ] Health check endpoint returning 200
- [ ] API endpoints responding correctly
- [ ] Database connection established and Atlas Search working
- [ ] Redis cache functional and optimized
- [ ] Log rotation configured
- [ ] Monitoring and alerting set up
- [ ] Backup strategy implemented
- [ ] Performance baseline established
- [ ] Security headers configured in Nginx
- [ ] Firewall rules applied

**Monitoring:**
- [ ] Application logs structured and searchable
- [ ] Error rates within acceptable thresholds
- [ ] Response times meeting SLA requirements
- [ ] Database query performance optimized
- [ ] Memory and CPU usage monitored
- [ ] Disk space monitoring configured

---

**Deployment Status**: ✅ Production Ready  
**Architecture**: Refactored v2.0 with enterprise patterns  
**Last Updated**: January 2025
