# Production Deployment Guide - Atlas Search Deduplication v2.0

## 🚀 **Overview**

This guide provides step-by-step instructions for deploying the refactored Atlas Search Deduplication application in production environments.

## 📋 **Prerequisites**

### **Infrastructure Requirements**
- **Python**: 3.9+ (recommended: 3.11)
- **MongoDB Atlas**: M10+ tier cluster with Atlas Search enabled
- **Redis**: For caching and rate limiting (optional but recommended)
- **SSL Certificate**: For HTTPS in production
- **Load Balancer**: For high availability (optional)

### **Environment Setup**
- **OS**: Linux (Ubuntu 20.04+ / CentOS 8+ / RHEL 8+)
- **RAM**: 2GB minimum, 4GB+ recommended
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
                    nginx supervisor redis-server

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

# Create virtual environment
python3.11 -m venv venv
source venv/bin/activate

# Install dependencies
pip install --upgrade pip
pip install -r requirements-refactored.txt

# Verify installation
python -c "from src.app.main import create_app; print('Installation successful')"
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
FLASK_SECRET_KEY=your-super-secret-production-key-change-this

# MongoDB Atlas Configuration
MONGODB_URI=mongodb+srv://username:password@cluster.mongodb.net/?retryWrites=true&w=majority
DB_NAME=atlas_dedup_prod
COLLECTION_NAME=customers

# Application Configuration
PORT=8000
HOST=0.0.0.0

# Redis Configuration (recommended for production)
REDIS_URL=redis://localhost:6379/0
CACHE_TYPE=RedisCache

# Security Settings
LOG_LEVEL=WARNING
ENABLE_SYSLOG=true

# Performance Settings
NUM_RECORDS=1000000
BATCH_SIZE=1000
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
    --secret-string "your-super-secret-key"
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

# Test connection
python -c "
from src.services.database import DatabaseService
from src.config.production import ProductionConfig

config = ProductionConfig()
db_service = DatabaseService(config)
success, message = db_service.test_connection()
print(f'Connection test: {\"SUCCESS\" if success else \"FAILED\"} - {message}')
"
```

## 🐳 **Docker Deployment**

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

# Health check
HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
  CMD curl -f http://localhost:8000/api/health || exit 1

EXPOSE 8000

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
    depends_on:
      - redis
    deploy:
      replicas: 2
      resources:
        limits:
          memory: 1G
        reservations:
          memory: 512M
    restart: unless-stopped

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    volumes:
      - redis_data:/data
    command: redis-server --appendonly yes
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
# Build image
docker build -t atlas-dedup:2.0.0 .

# Deploy with Docker Compose
docker-compose -f docker-compose.prod.yml up -d

# Verify deployment
docker-compose logs app
curl -f http://localhost:8000/api/health
```

## ⚙️ **System Service Setup**

### **Systemd Service**
```bash
# Create service file
sudo nano /etc/systemd/system/atlas-dedup.service
```

```ini
[Unit]
Description=Atlas Search Deduplication Application
After=network.target

[Service]
Type=exec
User=atlasapp
Group=atlasapp
WorkingDirectory=/home/atlasapp/atlas-search-deduplication
Environment=PATH=/home/atlasapp/atlas-search-deduplication/venv/bin
EnvironmentFile=/home/atlasapp/atlas-search-deduplication/.env.production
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
    ssl_ciphers HIGH:!aNULL:!MD5;

    # Security headers
    add_header X-Content-Type-Options nosniff;
    add_header X-Frame-Options DENY;
    add_header X-XSS-Protection "1; mode=block";
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains";

    # Rate limiting
    limit_req_zone $binary_remote_addr zone=api:10m rate=10r/s;
    
    location /api/ {
        limit_req zone=api burst=20 nodelay;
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
sudo ufw status
```

## 📊 **Monitoring Setup**

### **Log Configuration**
```bash
# Rotate application logs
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
}
```

### **Health Check Monitoring**
```bash
# Create health check script
cat > /home/atlasapp/health-check.sh << 'EOF'
#!/bin/bash
HEALTH_URL="http://localhost:8000/api/health"
RESPONSE=$(curl -s -o /dev/null -w "%{http_code}" $HEALTH_URL)

if [ $RESPONSE -ne 200 ]; then
    echo "Health check failed with status: $RESPONSE"
    # Send alert (integrate with your monitoring system)
    exit 1
else
    echo "Health check passed"
    exit 0
fi
EOF

chmod +x /home/atlasapp/health-check.sh

# Add to crontab
echo "*/5 * * * * /home/atlasapp/health-check.sh >> /var/log/atlas-health.log" | crontab -
```

## 🔄 **Deployment Process**

### **Blue-Green Deployment Script**
```bash
#!/bin/bash
# deploy.sh

set -e

APP_DIR="/home/atlasapp/atlas-search-deduplication"
BACKUP_DIR="/home/atlasapp/atlas-backup-$(date +%Y%m%d-%H%M%S)"

echo "Starting deployment process..."

# 1. Create backup
cp -r $APP_DIR $BACKUP_DIR
echo "Backup created at $BACKUP_DIR"

# 2. Pull latest code
cd $APP_DIR
git pull origin main

# 3. Install dependencies
source venv/bin/activate
pip install -r requirements-refactored.txt

# 4. Run tests
echo "Running tests..."
pytest tests/ -v --tb=short

# 5. Database migration (if needed)
# python migrate.py

# 6. Restart service
sudo systemctl restart atlas-dedup
sleep 10

# 7. Health check
if ! ./health-check.sh; then
    echo "Health check failed, rolling back..."
    sudo systemctl stop atlas-dedup
    rm -rf $APP_DIR
    mv $BACKUP_DIR $APP_DIR
    sudo systemctl start atlas-dedup
    exit 1
fi

echo "Deployment successful!"
```

## 🚨 **Troubleshooting**

### **Common Issues**

1. **Connection Timeout**
```bash
# Check MongoDB connectivity
telnet cluster0.mongodb.net 27017

# Verify DNS resolution
nslookup cluster0.mongodb.net

# Check firewall
sudo ufw status
```

2. **Memory Issues**
```bash
# Monitor memory usage
free -h
htop

# Adjust worker processes
# In gunicorn config: --workers 2 (reduce if memory constrained)
```

3. **SSL Certificate**
```bash
# Verify certificate
openssl x509 -in /etc/ssl/certs/your-domain.crt -text -noout

# Test SSL
curl -I https://your-domain.com
```

### **Log Analysis**
```bash
# Application logs
tail -f /home/atlasapp/atlas-search-deduplication/logs/atlas_search.log

# System service logs
sudo journalctl -u atlas-dedup -f

# Nginx logs
sudo tail -f /var/log/nginx/access.log
sudo tail -f /var/log/nginx/error.log
```

## ✅ **Post-Deployment Checklist**

- [ ] Health check endpoint returning 200
- [ ] MongoDB Atlas connection successful
- [ ] Redis cache functional (if enabled)
- [ ] SSL certificate valid and HTTPS working
- [ ] Rate limiting configured
- [ ] Log rotation configured
- [ ] Monitoring alerts configured
- [ ] Backup strategy implemented
- [ ] Security headers present
- [ ] Performance baseline established

## 📈 **Performance Tuning**

### **Application Level**
```python
# Gunicorn configuration
workers = multiprocessing.cpu_count() * 2 + 1
max_requests = 1000
max_requests_jitter = 100
preload_app = True
timeout = 120
keepalive = 2
```

### **Database Level**
```python
# MongoDB connection tuning
maxPoolSize = 50
minPoolSize = 5
maxIdleTimeMS = 30000
waitQueueTimeoutMS = 5000
```

### **Caching Strategy**
```python
# Redis configuration
maxmemory-policy = allkeys-lru
maxmemory = 256mb
save = 900 1 300 10 60 10000
```

This deployment guide ensures a production-ready, secure, and scalable deployment of the Atlas Search Deduplication application.
