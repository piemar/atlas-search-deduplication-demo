"""Development configuration."""
from .base import Config


class DevelopmentConfig(Config):
    """Development environment configuration."""
    
    @property
    def DEBUG(self) -> bool:
        """Enable debug mode."""
        return True
    
    @property
    def TESTING(self) -> bool:
        """Disable testing mode."""
        return False
    
    @property
    def LOG_LEVEL(self) -> str:
        """Set debug log level."""
        return 'DEBUG'
    
    @property
    def CACHE_TYPE(self) -> str:
        """Use simple cache for development."""
        return 'SimpleCache'
    
    @classmethod
    def init_app(cls, app):
        """Initialize development-specific settings."""
        Config.init_app(app)
        
        # Development-specific initialization
        import logging
        logging.basicConfig(
            level=logging.DEBUG,
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
