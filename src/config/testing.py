"""Testing configuration."""
from .base import Config


class TestingConfig(Config):
    """Testing environment configuration."""
    
    @property
    def DEBUG(self) -> bool:
        """Enable debug mode for testing."""
        return True
    
    @property
    def TESTING(self) -> bool:
        """Enable testing mode."""
        return True
    
    @property
    def MONGODB_URI(self) -> str:
        """Use test database."""
        return self.secrets_manager.get_secret('MONGODB_URI', 'mongodb://localhost:27017/test')
    
    @property
    def DB_NAME(self) -> str:
        """Use test database name."""
        return 'test_dedup_demo'
    
    @property
    def COLLECTION_NAME(self) -> str:
        """Use test collection name."""
        return 'test_consumers'
    
    @property
    def CACHE_TYPE(self) -> str:
        """Disable caching for testing."""
        return 'NullCache'
    
    @property
    def RATELIMIT_STORAGE_URL(self) -> str:
        """Use memory storage for rate limiting in tests."""
        return 'memory://'
    
    @property
    def SECRET_KEY(self) -> str:
        """Use test secret key."""
        return 'test-secret-key-not-for-production'
    
    @property
    def LOG_LEVEL(self) -> str:
        """Set test log level."""
        return 'DEBUG'
    
    @classmethod
    def init_app(cls, app):
        """Initialize testing-specific settings."""
        Config.init_app(app)
        
        # Testing-specific initialization
        import logging
        logging.basicConfig(level=logging.DEBUG)
