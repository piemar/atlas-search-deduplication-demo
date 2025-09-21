"""Custom exceptions for the application."""


class AtlasSearchError(Exception):
    """Base exception for application errors."""
    
    def __init__(self, message: str, error_code: str = None, details: dict = None):
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.details = details or {}
    
    def to_dict(self):
        """Convert exception to dictionary for JSON responses."""
        return {
            'error': self.__class__.__name__,
            'message': self.message,
            'error_code': self.error_code,
            'details': self.details
        }


class DatabaseConnectionError(AtlasSearchError):
    """Database connection related errors."""
    pass


class DatabaseOperationError(AtlasSearchError):
    """Database operation related errors."""
    pass


class ValidationError(AtlasSearchError):
    """Input validation related errors."""
    pass


class SearchIndexError(AtlasSearchError):
    """Atlas Search index related errors."""
    pass


class ConfigurationError(AtlasSearchError):
    """Configuration related errors."""
    pass


class AuthenticationError(AtlasSearchError):
    """Authentication related errors."""
    pass


class RateLimitError(AtlasSearchError):
    """Rate limiting related errors."""
    pass


class DuplicateDetectionError(AtlasSearchError):
    """Duplicate detection process errors."""
    pass


class CacheError(AtlasSearchError):
    """Cache related errors."""
    pass
