"""Base configuration class with secrets management."""
import os
import logging
from typing import Optional, Dict, Any
from abc import ABC


class SecretsManager:
    """Manages secrets from environment variables and external sources."""
    
    def __init__(self, environment: str = 'development'):
        self.environment = environment
    
    def get_secret(self, secret_name: str, default: Optional[str] = None) -> Optional[str]:
        """Get secret from environment or external secret manager."""
        # For development, use environment variables
        # For production, this would integrate with AWS Secrets Manager, Azure Key Vault, etc.
        
        if self.environment == 'production':
            return self._get_production_secret(secret_name, default)
        
        return os.getenv(secret_name, default)
    
    def _get_production_secret(self, secret_name: str, default: Optional[str] = None) -> Optional[str]:
        """Get secret from production secret manager."""
        # TODO: Implement integration with AWS Secrets Manager or similar
        # For now, fall back to environment variables with warning
        value = os.getenv(secret_name, default)
        if value is None:
            logging.warning(f"Production secret '{secret_name}' not found")
        return value
    
    def get_required_secret(self, secret_name: str) -> str:
        """Get required secret, raise exception if not found."""
        value = self.get_secret(secret_name)
        if value is None:
            raise ValueError(f"Required secret '{secret_name}' not found")
        return value


class Config(ABC):
    """Base configuration class."""
    
    def __init__(self):
        self.environment = os.getenv('FLASK_ENV', 'development')
        self.secrets_manager = SecretsManager(self.environment)
    
    # Flask Configuration
    @property
    def SECRET_KEY(self) -> str:
        """Flask secret key for session management."""
        return self.secrets_manager.get_required_secret('FLASK_SECRET_KEY')
    
    @property
    def DEBUG(self) -> bool:
        """Enable debug mode."""
        return False
    
    @property
    def TESTING(self) -> bool:
        """Enable testing mode."""
        return False
    
    # MongoDB Configuration
    @property
    def MONGODB_URI(self) -> str:
        """MongoDB connection string."""
        return self.secrets_manager.get_required_secret('MONGODB_URI')
    
    @property
    def DB_NAME(self) -> str:
        """Database name."""
        return self.secrets_manager.get_secret('DB_NAME', 'dedup_demo')
    
    @property
    def COLLECTION_NAME(self) -> str:
        """Collection name."""
        return self.secrets_manager.get_secret('COLLECTION_NAME', 'consumers')
    
    # Application Configuration
    @property
    def PORT(self) -> int:
        """Application port."""
        return int(self.secrets_manager.get_secret('PORT', '6000'))
    
    @property
    def HOST(self) -> str:
        """Application host."""
        return self.secrets_manager.get_secret('HOST', '0.0.0.0')
    
    # Cache Configuration
    @property
    def CACHE_TYPE(self) -> str:
        """Cache type."""
        return self.secrets_manager.get_secret('CACHE_TYPE', 'SimpleCache')
    
    @property
    def CACHE_DEFAULT_TIMEOUT(self) -> int:
        """Default cache timeout in seconds."""
        return int(self.secrets_manager.get_secret('CACHE_DEFAULT_TIMEOUT', '300'))
    
    @property
    def CACHE_THRESHOLD(self) -> int:
        """Maximum number of cached items."""
        return int(self.secrets_manager.get_secret('CACHE_THRESHOLD', '500'))
    
    @property
    def REDIS_URL(self) -> Optional[str]:
        """Redis connection URL."""
        return self.secrets_manager.get_secret('REDIS_URL')
    
    # Rate Limiting Configuration
    @property
    def RATELIMIT_STORAGE_URL(self) -> Optional[str]:
        """Rate limit storage URL."""
        return self.REDIS_URL or 'memory://'
    
    @property
    def RATELIMIT_DEFAULT(self) -> str:
        """Default rate limit."""
        return "1000 per day, 100 per hour"
    
    # Logging Configuration
    @property
    def LOG_LEVEL(self) -> str:
        """Logging level."""
        return self.secrets_manager.get_secret('LOG_LEVEL', 'INFO')
    
    # Data Generation Configuration
    @property
    def NUM_RECORDS(self) -> int:
        """Number of records for data generation."""
        return int(self.secrets_manager.get_secret('NUM_RECORDS', '21000000'))
    
    @property
    def DUPLICATE_PERCENTAGE(self) -> float:
        """Percentage of duplicate records."""
        return float(self.secrets_manager.get_secret('DUPLICATE_PERCENTAGE', '0.2'))
    
    @property
    def BATCH_SIZE(self) -> int:
        """Batch size for operations."""
        return int(self.secrets_manager.get_secret('BATCH_SIZE', '1000'))
    
    # Default Application Settings
    @property
    def DEFAULT_SETTINGS(self) -> Dict[str, Any]:
        """Default application settings."""
        return {
            'similarity_threshold': 0,  # 0% of 160 points - show all matches
            'search_score_threshold': 0.0,  # Minimum Atlas Search score
            'high_confidence_threshold': 70,  # High confidence similarity %
            'medium_confidence_threshold': 40,  # Medium confidence similarity %
            'max_results': 10,  # Maximum duplicate results to show
            'demo_mode': False  # Enable demo mode with detailed explanations
        }
    
    @classmethod
    def init_app(cls, app):
        """Initialize application with configuration."""
        pass
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary."""
        return {
            'environment': self.environment,
            'debug': self.DEBUG,
            'testing': self.TESTING,
            'db_name': self.DB_NAME,
            'collection_name': self.COLLECTION_NAME,
            'port': self.PORT,
            'host': self.HOST,
            'cache_type': self.CACHE_TYPE,
            'log_level': self.LOG_LEVEL
        }
