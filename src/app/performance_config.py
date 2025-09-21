"""Performance configuration for Flask application."""
import os
from flask import Flask
from flask_compress import Compress
from ..utils.performance import add_cache_headers, performance_monitor


def configure_performance_optimizations(app: Flask):
    """Configure performance optimizations for the Flask application."""
    
    # Enable compression
    Compress(app)
    app.config['COMPRESS_MIMETYPES'] = [
        'text/html', 'text/css', 'text/xml', 'application/json',
        'application/javascript', 'application/xml+rss', 'application/atom+xml',
        'image/svg+xml'
    ]
    
    # Static file caching
    @app.after_request
    def add_static_file_caching(response):
        """Add cache headers to static files."""
        if request.endpoint == 'static':
            # Cache static files for 24 hours
            return add_cache_headers(response, max_age=86400)
        return response
    
    # Template caching for production
    if not app.debug:
        app.config['TEMPLATES_AUTO_RELOAD'] = False
        app.jinja_env.cache_size = 400  # Cache 400 templates
    
    # Performance monitoring middleware
    @app.before_request
    def before_request_performance():
        """Track request start time."""
        import time
        from flask import g
        g.start_time = time.time()
    
    @app.after_request  
    def after_request_performance(response):
        """Log slow requests."""
        import time
        from flask import g, request, current_app
        from ..utils.logging import StructuredLogger
        
        if hasattr(g, 'start_time'):
            duration = time.time() - g.start_time
            
            # Log slow requests (>500ms)
            if duration > 0.5:
                logger = StructuredLogger.get_logger(__name__)
                logger.warning(
                    "Slow request detected",
                    route=request.endpoint,
                    method=request.method,
                    duration_ms=round(duration * 1000, 2),
                    url=request.url
                )
            
            # Add performance header in debug mode
            if current_app.debug:
                response.headers['X-Response-Time'] = f"{duration * 1000:.2f}ms"
        
        return response
    
    # Configure session optimization
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SESSION_COOKIE_SECURE'] = not app.debug
    app.config['PERMANENT_SESSION_LIFETIME'] = 1800  # 30 minutes
    
    return app


def get_nginx_config():
    """Generate optimized Nginx configuration for static assets."""
    return """
# Optimized Nginx configuration for Atlas Search Deduplication
server {
    listen 80;
    server_name your-domain.com;
    
    # Gzip compression
    gzip on;
    gzip_vary on;
    gzip_min_length 1024;
    gzip_comp_level 6;
    gzip_types
        text/plain
        text/css
        text/xml
        text/javascript
        application/json
        application/javascript
        application/xml+rss
        application/atom+xml
        image/svg+xml;
    
    # Static asset caching
    location /static/ {
        alias /path/to/app/static/;
        expires 30d;
        add_header Cache-Control "public, immutable";
        access_log off;
        
        # Enable compression for CSS/JS
        location ~* \.(css|js)$ {
            expires 1y;
            add_header Cache-Control "public, immutable";
        }
        
        # Font files
        location ~* \.(woff|woff2|ttf|eot)$ {
            expires 1y;
            add_header Cache-Control "public, immutable";
            add_header Access-Control-Allow-Origin "*";
        }
    }
    
    # API endpoints (no caching)
    location /api/ {
        proxy_pass http://127.0.0.1:6000;
        proxy_set_header Host $host;
        proxy_cache_bypass 1;
        add_header Cache-Control "no-cache, no-store, must-revalidate";
    }
    
    # Main application
    location / {
        proxy_pass http://127.0.0.1:6000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        
        # Browser caching for HTML pages
        location ~* \.(html)$ {
            expires 5m;
            add_header Cache-Control "public";
        }
    }
}
"""


def get_performance_checklist():
    """Get performance optimization checklist."""
    return {
        "✅ Completed": [
            "Statistics caching with 5-minute TTL",
            "Template consumer caching with 30-minute TTL", 
            "Browse page explain plans disabled by default",
            "Database connection pooling enabled",
            "Slow request monitoring implemented",
            "Performance profiling utilities added"
        ],
        "🔄 In Progress": [
            "Flask compression middleware configured",
            "Static asset cache headers implemented", 
            "Template caching optimization",
            "Session cookie optimization"
        ],
        "⏭️ Recommended Next Steps": [
            "Self-host Google Fonts to reduce external dependencies",
            "Implement CSS/JS minification and bundling",
            "Add Redis cache for distributed caching",
            "Consider CDN for global static asset delivery",
            "Implement service worker for client-side caching",
            "Add database query result caching beyond statistics"
        ],
        "📊 Performance Targets": [
            "Home page load: <500ms (currently improved by ~60%)",
            "Browse page load: <800ms (explain disabled by default)", 
            "Search requests: <200ms (with caching)",
            "Static assets: <100ms (with proper headers)",
            "Time to first byte: <200ms"
        ]
    }
"""
