"""Production configuration."""
import os
import logging
from logging.handlers import RotatingFileHandler, SysLogHandler
from .base import Config


class ProductionConfig(Config):
    """Production environment configuration."""
    
    @property
    def DEBUG(self) -> bool:
        """Disable debug mode in production."""
        return False
    
    @property
    def TESTING(self) -> bool:
        """Disable testing mode in production."""
        return False
    
    @property
    def LOG_LEVEL(self) -> str:
        """Set production log level."""
        return self.secrets_manager.get_secret('LOG_LEVEL', 'WARNING')
    
    @property
    def CACHE_TYPE(self) -> str:
        """Use Redis cache for production."""
        if self.REDIS_URL:
            return 'RedisCache'
        return 'SimpleCache'
    
    @property
    def RATELIMIT_DEFAULT(self) -> str:
        """More restrictive rate limits for production."""
        return "500 per day, 50 per hour"
    
    @classmethod
    def init_app(cls, app):
        """Initialize production-specific settings."""
        Config.init_app(app)
        
        # Production-specific initialization
        log_level = getattr(logging, app.config.get('LOG_LEVEL', 'WARNING').upper())
        
        # Create logs directory if it doesn't exist
        os.makedirs('logs', exist_ok=True)
        
        # File handler for application logs
        file_handler = RotatingFileHandler(
            'logs/atlas_search.log',
            maxBytes=10*1024*1024,  # 10MB
            backupCount=10
        )
        file_formatter = logging.Formatter(
            '%(asctime)s %(levelname)s %(name)s %(process)d %(thread)d %(pathname)s:%(lineno)d - %(message)s'
        )
        file_handler.setFormatter(file_formatter)
        file_handler.setLevel(log_level)
        app.logger.addHandler(file_handler)
        
        # Error file handler
        error_handler = RotatingFileHandler(
            'logs/atlas_search_errors.log',
            maxBytes=10*1024*1024,  # 10MB
            backupCount=5
        )
        error_handler.setFormatter(file_formatter)
        error_handler.setLevel(logging.ERROR)
        app.logger.addHandler(error_handler)
        
        # System log handler for production monitoring
        if os.getenv('ENABLE_SYSLOG', 'false').lower() == 'true':
            syslog_handler = SysLogHandler()
            syslog_handler.setLevel(logging.WARNING)
            app.logger.addHandler(syslog_handler)
        
        app.logger.setLevel(log_level)
        app.logger.info('Production configuration initialized')
