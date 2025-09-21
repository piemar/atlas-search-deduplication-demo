"""Main application factory with dependency injection."""
import os
import time
import atexit
from flask import Flask
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_caching import Cache

from ..config import get_config
from ..services.database import DatabaseService, DatabaseOperations
from ..services.duplicate_detection import DuplicateDetectionService
from ..utils.logging import StructuredLogger
from ..utils.exceptions import ConfigurationError
from ..api.routes import api_bp, init_api_limiter

logger = StructuredLogger.get_logger(__name__)


def create_app(environment_name: str = None) -> Flask:
    """
    Application factory with dependency injection.
    
    Args:
        environment_name: Environment configuration name
        
    Returns:
        Configured Flask application
    """
    # Get configuration
    config_class = get_config(environment_name)
    config = config_class()
    
    # Configure logging before creating app
    StructuredLogger.configure_logging(
        environment=config.environment,
        log_level=config.LOG_LEVEL
    )
    
    logger.info(
        "Creating application",
        environment=config.environment,
        debug=config.DEBUG,
        testing=config.TESTING
    )
    
    # Create Flask app
    app = Flask(__name__, 
                template_folder='../../templates',
                static_folder='../../static')
    
    # Configure Flask app
    _configure_app(app, config)
    
    # Initialize extensions
    cache = _init_cache(app, config)
    limiter = _init_rate_limiter(app, config)
    
    # Initialize services with dependency injection
    _init_services(app, config)
    
    # Register blueprints
    _register_blueprints(app, limiter)
    
    # Register error handlers
    _register_error_handlers(app)
    
    # Add application metadata
    app.version = '2.0.0'
    app.start_time = time.time()
    app.config_info = config.to_dict()
    
    # Register cleanup handlers
    _register_cleanup_handlers(app)
    
    logger.info(
        "Application created successfully",
        version=app.version,
        environment=config.environment
    )
    
    return app


def _configure_app(app: Flask, config) -> None:
    """Configure Flask application."""
    # Basic Flask configuration
    app.secret_key = config.SECRET_KEY
    app.config['DEBUG'] = config.DEBUG
    app.config['TESTING'] = config.TESTING
    
    # Custom configuration
    app.config['DB_NAME'] = config.DB_NAME
    app.config['COLLECTION_NAME'] = config.COLLECTION_NAME
    app.config['ENVIRONMENT'] = config.environment
    
    # Cache configuration
    app.config['CACHE_TYPE'] = config.CACHE_TYPE
    app.config['CACHE_DEFAULT_TIMEOUT'] = config.CACHE_DEFAULT_TIMEOUT
    app.config['CACHE_THRESHOLD'] = config.CACHE_THRESHOLD
    
    if config.REDIS_URL:
        app.config['CACHE_REDIS_URL'] = config.REDIS_URL
    
    # Rate limiting configuration
    app.config['RATELIMIT_STORAGE_URL'] = config.RATELIMIT_STORAGE_URL
    app.config['RATELIMIT_DEFAULT'] = config.RATELIMIT_DEFAULT
    
    logger.debug("Flask application configured", cache_type=config.CACHE_TYPE)


def _init_cache(app: Flask, config) -> Cache:
    """Initialize caching."""
    cache = Cache()
    
    try:
        cache.init_app(app)
        
        # Test cache functionality
        test_key = '_app_init_test'
        cache.set(test_key, {'test': True}, timeout=10)
        test_result = cache.get(test_key)
        cache.delete(test_key)
        
        if test_result and test_result.get('test'):
            logger.info("Cache initialized successfully", cache_type=config.CACHE_TYPE)
        else:
            logger.warning("Cache test failed, but cache is initialized")
        
        app.cache = cache
        return cache
        
    except Exception as e:
        logger.error("Failed to initialize cache", error=str(e))
        # Initialize null cache as fallback
        app.config['CACHE_TYPE'] = 'NullCache'
        cache.init_app(app)
        app.cache = cache
        return cache


def _init_rate_limiter(app: Flask, config) -> Limiter:
    """Initialize rate limiter."""
    try:
        limiter = Limiter(
            app=app,
            key_func=get_remote_address,
            default_limits=[config.RATELIMIT_DEFAULT],
            headers_enabled=True,
            retry_after="http-date"
        )
        
        logger.info(
            "Rate limiter initialized",
            default_limits=config.RATELIMIT_DEFAULT,
            storage=config.RATELIMIT_STORAGE_URL
        )
        
        app.limiter = limiter
        return limiter
        
    except Exception as e:
        logger.error("Failed to initialize rate limiter", error=str(e))
        raise ConfigurationError(f"Rate limiter initialization failed: {e}")


def _init_services(app: Flask, config) -> None:
    """Initialize application services with dependency injection."""
    try:
        logger.info("Initializing application services")
        
        # Initialize database service
        db_service = DatabaseService(config)
        
        # Connect to database
        if not db_service.connect():
            raise ConfigurationError("Failed to connect to database")
        
        # Test database and Atlas Search
        db_success, db_message = db_service.test_connection()
        if not db_success:
            logger.warning(f"Database test failed: {db_message}")
            # Don't fail startup, but log the issue
        
        # Initialize database operations
        db_operations = DatabaseOperations(db_service)
        
        # Initialize duplicate detection service
        duplicate_service = DuplicateDetectionService(db_service, config.DEFAULT_SETTINGS)
        
        # Attach services to app for dependency injection
        app.db_service = db_service
        app.db_operations = db_operations
        app.duplicate_service = duplicate_service
        
        logger.info(
            "Services initialized successfully",
            database_connected=db_success,
            database_message=db_message
        )
        
    except Exception as e:
        logger.error("Failed to initialize services", error=str(e), exc_info=True)
        raise ConfigurationError(f"Service initialization failed: {e}")


def _register_blueprints(app: Flask, limiter: Limiter) -> None:
    """Register application blueprints."""
    try:
        # Initialize API limiter
        init_api_limiter(limiter)
        
        # Register API blueprint
        app.register_blueprint(api_bp)
        
        # Register web blueprint
        from ..web.routes import web_bp
        app.register_blueprint(web_bp)
        
        logger.info("Blueprints registered successfully")
        
    except Exception as e:
        logger.error("Failed to register blueprints", error=str(e))
        raise ConfigurationError(f"Blueprint registration failed: {e}")


def _register_error_handlers(app: Flask) -> None:
    """Register global error handlers."""
    
    @app.errorhandler(429)
    def handle_rate_limit_exceeded(error):
        """Handle rate limit exceeded errors."""
        logger.warning(
            "Rate limit exceeded",
            remote_addr=get_remote_address(),
            limit=str(error.limit) if hasattr(error, 'limit') else 'unknown',
            retry_after=getattr(error, 'retry_after', 'unknown')
        )
        
        return {
            'error': 'RateLimitExceeded',
            'message': f'Rate limit exceeded. Limit: {error.limit}',
            'retry_after': error.retry_after
        }, 429
    
    @app.errorhandler(404)
    def handle_not_found(error):
        """Handle 404 errors."""
        return {
            'error': 'NotFound',
            'message': 'The requested resource was not found',
            'error_code': 'NOT_FOUND'
        }, 404
    
    @app.errorhandler(500)
    def handle_internal_error(error):
        """Handle 500 errors."""
        logger.error("Internal server error", error=str(error), exc_info=True)
        return {
            'error': 'InternalServerError',
            'message': 'An internal server error occurred',
            'error_code': 'INTERNAL_ERROR'
        }, 500
    
    logger.debug("Error handlers registered")


def _register_cleanup_handlers(app: Flask) -> None:
    """Register cleanup handlers for graceful shutdown."""
    
    def cleanup_services():
        """Cleanup services on shutdown."""
        try:
            if hasattr(app, 'db_service'):
                app.db_service.cleanup()
                logger.info("Services cleaned up successfully")
        except Exception as e:
            logger.error("Error during service cleanup", error=str(e))
    
    # Register cleanup with atexit
    atexit.register(cleanup_services)
    
    # Also register with Flask teardown
    @app.teardown_appcontext
    def cleanup_request_context(exception=None):
        """Cleanup request context."""
        if exception:
            logger.error("Request context cleanup with exception", error=str(exception))
    
    logger.debug("Cleanup handlers registered")


def create_production_app() -> Flask:
    """Create production application."""
    return create_app('production')


def create_development_app() -> Flask:
    """Create development application."""
    return create_app('development')


def create_testing_app() -> Flask:
    """Create testing application."""
    return create_app('testing')
