"""Performance optimization utilities."""
import time
from functools import wraps
from flask import request, g, current_app
from ..utils.logging import StructuredLogger

logger = StructuredLogger.get_logger(__name__)


def add_cache_headers(response, max_age=300):
    """Add cache headers to response."""
    response.headers['Cache-Control'] = f'public, max-age={max_age}'
    response.headers['Expires'] = time.strftime(
        '%a, %d %b %Y %H:%M:%S GMT', 
        time.gmtime(time.time() + max_age)
    )
    return response


def performance_monitor(func):
    """Decorator to monitor route performance."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        start_time = time.time()
        
        # Execute the route function
        result = func(*args, **kwargs)
        
        # Log performance metrics
        execution_time = time.time() - start_time
        logger.info(
            "Route performance",
            route=request.endpoint,
            method=request.method,
            execution_time_ms=round(execution_time * 1000, 2),
            slow_request=execution_time > 1.0
        )
        
        # Add performance headers for debugging
        if hasattr(current_app, 'config') and current_app.debug:
            if hasattr(result, 'headers'):
                result.headers['X-Response-Time'] = f"{execution_time * 1000:.2f}ms"
        
        return result
    
    return wrapper


def optimize_static_assets():
    """Configuration for static asset optimization."""
    return {
        # CSS optimizations
        'css_cache_age': 86400,  # 24 hours
        'css_minify': True,
        'css_bundle': True,
        
        # JS optimizations  
        'js_cache_age': 86400,  # 24 hours
        'js_minify': True,
        'js_bundle': True,
        
        # Image optimizations
        'image_cache_age': 604800,  # 7 days
        'image_optimize': True,
        
        # Font optimizations
        'font_cache_age': 2592000,  # 30 days
        'font_preload': True,
        
        # Compression
        'enable_gzip': True,
        'enable_brotli': True
    }


def get_performance_recommendations():
    """Get performance optimization recommendations."""
    return {
        'database': [
            "✅ Statistics caching implemented (5-minute TTL)",
            "✅ Template consumer caching (30-minute TTL)", 
            "✅ Connection pooling enabled",
            "⚠️ Consider adding Redis for distributed caching",
            "💡 Monitor slow queries (>100ms) in production"
        ],
        'static_assets': [
            "⚠️ External font dependencies add latency",
            "💡 Consider self-hosting Google Fonts",
            "💡 Implement CSS/JS minification and bundling",
            "💡 Add far-future expires headers for static assets",
            "💡 Enable gzip/brotli compression"
        ],
        'templates': [
            "✅ Template caching improved with TTL",
            "💡 Consider template fragment caching for complex pages",
            "💡 Use lazy loading for non-critical content",
            "💡 Implement progressive loading for browse pages"
        ],
        'application': [
            "✅ Expensive database operations cached",
            "✅ Browse page explain plans disabled by default",
            "💡 Consider pagination for large result sets",
            "💡 Implement client-side caching with service workers",
            "💡 Add CDN for global performance"
        ]
    }


class PerformanceProfiler:
    """Simple performance profiler for development."""
    
    def __init__(self):
        self.metrics = {}
    
    def start_timer(self, name: str):
        """Start timing an operation."""
        self.metrics[name] = {'start': time.time()}
    
    def end_timer(self, name: str):
        """End timing and record duration."""
        if name in self.metrics:
            self.metrics[name]['end'] = time.time()
            self.metrics[name]['duration'] = self.metrics[name]['end'] - self.metrics[name]['start']
            return self.metrics[name]['duration']
        return None
    
    def get_summary(self):
        """Get performance summary."""
        summary = {}
        total_time = 0
        
        for name, data in self.metrics.items():
            if 'duration' in data:
                summary[name] = {
                    'duration_ms': round(data['duration'] * 1000, 2),
                    'percentage': 0  # Will be calculated after total
                }
                total_time += data['duration']
        
        # Calculate percentages
        for name in summary:
            if total_time > 0:
                summary[name]['percentage'] = round(
                    (summary[name]['duration_ms'] / (total_time * 1000)) * 100, 1
                )
        
        return {
            'operations': summary,
            'total_time_ms': round(total_time * 1000, 2)
        }
    
    def clear(self):
        """Clear all metrics."""
        self.metrics.clear()
