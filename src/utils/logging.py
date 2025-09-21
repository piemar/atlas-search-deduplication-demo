"""Structured logging utilities."""
import logging
import sys
import json
import time
from datetime import datetime
from typing import Dict, Any, Optional
from functools import wraps
import structlog


class StructuredLogger:
    """Structured logging setup and utilities."""
    
    @staticmethod
    def configure_logging(environment: str = 'development', log_level: str = 'INFO'):
        """Configure structured logging for the application."""
        # Determine if we're in production
        is_production = environment == 'production'
        level = getattr(logging, log_level.upper(), logging.INFO)
        
        # Configure structlog
        structlog.configure(
            processors=[
                structlog.stdlib.filter_by_level,
                structlog.stdlib.add_logger_name,
                structlog.stdlib.add_log_level,
                structlog.stdlib.PositionalArgumentsFormatter(),
                structlog.processors.TimeStamper(fmt="iso"),
                structlog.processors.StackInfoRenderer(),
                structlog.processors.format_exc_info,
                structlog.processors.UnicodeDecoder(),
                structlog.dev.ConsoleRenderer() if not is_production
                else structlog.processors.JSONRenderer(),
            ],
            wrapper_class=structlog.stdlib.BoundLogger,
            logger_factory=structlog.stdlib.LoggerFactory(),
            cache_logger_on_first_use=True,
        )
        
        # Configure standard logging
        root_logger = logging.getLogger()
        root_logger.setLevel(level)
        
        # Remove default handlers
        for handler in root_logger.handlers[:]:
            root_logger.removeHandler(handler)
        
        # Console handler
        console_handler = logging.StreamHandler(sys.stdout)
        if is_production:
            console_formatter = JsonFormatter()
        else:
            console_formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            )
        console_handler.setFormatter(console_formatter)
        root_logger.addHandler(console_handler)
        
        return structlog.get_logger(__name__)
    
    @staticmethod
    def get_logger(name: str = None) -> structlog.stdlib.BoundLogger:
        """Get a structured logger instance."""
        return structlog.get_logger(name or __name__)


class JsonFormatter(logging.Formatter):
    """JSON formatter for production logging."""
    
    def format(self, record):
        """Format log record as JSON."""
        log_entry = {
            'timestamp': datetime.utcnow().isoformat(),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
            'module': record.module,
            'function': record.funcName,
            'line': record.lineno,
        }
        
        # Add exception information if present
        if record.exc_info:
            log_entry['exception'] = self.formatException(record.exc_info)
        
        # Add extra fields
        for key, value in record.__dict__.items():
            if key not in ['name', 'msg', 'args', 'levelname', 'levelno', 'pathname',
                          'filename', 'module', 'lineno', 'funcName', 'created',
                          'msecs', 'relativeCreated', 'thread', 'threadName',
                          'processName', 'process', 'getMessage', 'exc_info',
                          'exc_text', 'stack_info']:
                log_entry[key] = value
        
        return json.dumps(log_entry)


class RequestLogger:
    """Request logging utilities for Flask applications."""
    
    def __init__(self, logger: structlog.stdlib.BoundLogger):
        self.logger = logger
    
    def log_request_start(self, request_id: str, method: str, path: str, 
                         remote_addr: str, user_agent: str = None) -> None:
        """Log request start."""
        self.logger.info(
            "Request started",
            request_id=request_id,
            method=method,
            path=path,
            remote_addr=remote_addr,
            user_agent=user_agent
        )
    
    def log_request_end(self, request_id: str, status_code: int, 
                       duration_ms: float, response_size: int = None) -> None:
        """Log request completion."""
        self.logger.info(
            "Request completed",
            request_id=request_id,
            status_code=status_code,
            duration_ms=duration_ms,
            response_size=response_size
        )
    
    def log_request_error(self, request_id: str, error: Exception, 
                         status_code: int = 500) -> None:
        """Log request error."""
        self.logger.error(
            "Request failed",
            request_id=request_id,
            error_type=type(error).__name__,
            error_message=str(error),
            status_code=status_code,
            exc_info=True
        )


def log_function_call(logger: structlog.stdlib.BoundLogger = None):
    """Decorator to log function calls with parameters and execution time."""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            func_logger = logger or StructuredLogger.get_logger()
            func_name = f"{func.__module__}.{func.__name__}"
            
            # Sanitize arguments for logging
            safe_args = _sanitize_args(args)
            safe_kwargs = _sanitize_kwargs(kwargs)
            
            start_time = time.time()
            
            func_logger.debug(
                "Function called",
                function=func_name,
                args=safe_args,
                kwargs=safe_kwargs
            )
            
            try:
                result = func(*args, **kwargs)
                execution_time = (time.time() - start_time) * 1000
                
                func_logger.debug(
                    "Function completed successfully",
                    function=func_name,
                    execution_time_ms=round(execution_time, 2)
                )
                
                return result
            
            except Exception as e:
                execution_time = (time.time() - start_time) * 1000
                
                func_logger.error(
                    "Function failed",
                    function=func_name,
                    execution_time_ms=round(execution_time, 2),
                    error_type=type(e).__name__,
                    error_message=str(e),
                    exc_info=True
                )
                raise
        
        return wrapper
    return decorator


def log_database_operation(operation_type: str, collection: str = None):
    """Decorator to log database operations."""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            logger = StructuredLogger.get_logger()
            start_time = time.time()
            
            logger.debug(
                "Database operation started",
                operation=operation_type,
                collection=collection,
                function=func.__name__
            )
            
            try:
                result = func(*args, **kwargs)
                execution_time = (time.time() - start_time) * 1000
                
                # Log result metadata if available
                result_metadata = {}
                if hasattr(result, 'acknowledged'):
                    result_metadata['acknowledged'] = result.acknowledged
                if hasattr(result, 'inserted_id'):
                    result_metadata['inserted_id'] = str(result.inserted_id)
                if hasattr(result, 'modified_count'):
                    result_metadata['modified_count'] = result.modified_count
                if hasattr(result, 'deleted_count'):
                    result_metadata['deleted_count'] = result.deleted_count
                if isinstance(result, list):
                    result_metadata['result_count'] = len(result)
                
                logger.info(
                    "Database operation completed",
                    operation=operation_type,
                    collection=collection,
                    execution_time_ms=round(execution_time, 2),
                    **result_metadata
                )
                
                return result
            
            except Exception as e:
                execution_time = (time.time() - start_time) * 1000
                
                logger.error(
                    "Database operation failed",
                    operation=operation_type,
                    collection=collection,
                    execution_time_ms=round(execution_time, 2),
                    error_type=type(e).__name__,
                    error_message=str(e),
                    exc_info=True
                )
                raise
        
        return wrapper
    return decorator


def _sanitize_args(args: tuple) -> list:
    """Sanitize function arguments for logging."""
    sanitized = []
    for arg in args:
        if isinstance(arg, str) and len(arg) > 100:
            sanitized.append(arg[:100] + '...')
        elif hasattr(arg, '__dict__'):
            # For objects, just log the type
            sanitized.append(f"<{type(arg).__name__} object>")
        else:
            sanitized.append(arg)
    return sanitized


def _sanitize_kwargs(kwargs: Dict[str, Any]) -> Dict[str, Any]:
    """Sanitize function keyword arguments for logging."""
    sanitized = {}
    sensitive_keys = ['password', 'secret', 'token', 'key', 'auth']
    
    for key, value in kwargs.items():
        if any(sensitive in key.lower() for sensitive in sensitive_keys):
            sanitized[key] = '***REDACTED***'
        elif isinstance(value, str) and len(value) > 100:
            sanitized[key] = value[:100] + '...'
        elif hasattr(value, '__dict__'):
            sanitized[key] = f"<{type(value).__name__} object>"
        else:
            sanitized[key] = value
    
    return sanitized


# Global logger instance
logger = StructuredLogger.get_logger(__name__)
