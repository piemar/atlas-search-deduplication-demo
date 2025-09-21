"""Configuration management for Atlas Search Deduplication application."""
from .base import Config
from .development import DevelopmentConfig
from .production import ProductionConfig
from .testing import TestingConfig

config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig
}

def get_config(environment_name=None):
    """Get configuration for the specified environment."""
    if environment_name is None:
        import os
        environment_name = os.getenv('FLASK_ENV', 'development')
    
    return config.get(environment_name, config['default'])
