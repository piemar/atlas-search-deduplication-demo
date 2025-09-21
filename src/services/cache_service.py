"""Cache service for performance optimization."""
import time
import json
from typing import Dict, Any, Optional, Callable
from functools import wraps
from ..utils.logging import StructuredLogger

logger = StructuredLogger.get_logger(__name__)


class CacheService:
    """Application-level caching service."""
    
    def __init__(self):
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._default_ttl = 300  # 5 minutes default
    
    def get(self, key: str) -> Optional[Any]:
        """Get cached value."""
        if key in self._cache:
            entry = self._cache[key]
            if time.time() < entry['expires_at']:
                logger.debug(f"Cache hit: {key}")
                return entry['value']
            else:
                # Expired, remove it
                del self._cache[key]
                logger.debug(f"Cache expired: {key}")
        
        logger.debug(f"Cache miss: {key}")
        return None
    
    def set(self, key: str, value: Any, ttl: int = None) -> None:
        """Set cached value."""
        ttl = ttl or self._default_ttl
        self._cache[key] = {
            'value': value,
            'expires_at': time.time() + ttl,
            'cached_at': time.time()
        }
        logger.debug(f"Cache set: {key} (TTL: {ttl}s)")
    
    def delete(self, key: str) -> None:
        """Delete cached value."""
        if key in self._cache:
            del self._cache[key]
            logger.debug(f"Cache deleted: {key}")
    
    def clear(self) -> None:
        """Clear all cached values."""
        self._cache.clear()
        logger.info("Cache cleared")
    
    def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics."""
        active_entries = 0
        expired_entries = 0
        current_time = time.time()
        
        for entry in self._cache.values():
            if current_time < entry['expires_at']:
                active_entries += 1
            else:
                expired_entries += 1
        
        return {
            'total_entries': len(self._cache),
            'active_entries': active_entries,
            'expired_entries': expired_entries,
            'cache_size_bytes': len(json.dumps(self._cache))
        }


def cached(ttl: int = 300, key_prefix: str = ""):
    """Decorator for caching function results."""
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(self, *args, **kwargs):
            # Generate cache key
            key_parts = [key_prefix or func.__name__]
            if args:
                key_parts.extend([str(arg) for arg in args])
            if kwargs:
                key_parts.extend([f"{k}:{v}" for k, v in sorted(kwargs.items())])
            cache_key = ":".join(key_parts)
            
            # Try to get from cache
            if hasattr(self, '_cache_service'):
                cached_result = self._cache_service.get(cache_key)
                if cached_result is not None:
                    return cached_result
            
            # Execute function and cache result
            result = func(self, *args, **kwargs)
            
            if hasattr(self, '_cache_service'):
                self._cache_service.set(cache_key, result, ttl)
            
            return result
        return wrapper
    return decorator
