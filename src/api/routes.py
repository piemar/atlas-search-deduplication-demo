"""API routes for duplicate detection."""
import time
import uuid
from flask import Blueprint, request, jsonify, current_app
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from typing import Dict, Any

from ..models.customer import CustomerSearchCriteria
from ..services.duplicate_detection import DuplicateDetectionService
from ..utils.exceptions import AtlasSearchError, ValidationError, DatabaseConnectionError
from ..utils.validators import InputValidator
from ..utils.logging import StructuredLogger, RequestLogger

logger = StructuredLogger.get_logger(__name__)
request_logger = RequestLogger(logger)

# Create API blueprint
api_bp = Blueprint('api', __name__, url_prefix='/api')

# Rate limiter will be initialized in application factory
limiter = None


def init_api_limiter(app_limiter: Limiter):
    """Initialize rate limiter for API routes."""
    global limiter
    limiter = app_limiter


@api_bp.before_request
def before_api_request():
    """Before request handler for API endpoints."""
    request_id = str(uuid.uuid4())
    request.request_id = request_id
    
    # Log API request start
    request_logger.log_request_start(
        request_id=request_id,
        method=request.method,
        path=request.path,
        remote_addr=get_remote_address(),
        user_agent=request.headers.get('User-Agent')
    )


@api_bp.after_request
def after_api_request(response):
    """After request handler for API endpoints."""
    if hasattr(request, 'request_id'):
        duration = (time.time() - getattr(request, 'start_time', time.time())) * 1000
        
        # Log API request completion
        request_logger.log_request_end(
            request_id=request.request_id,
            status_code=response.status_code,
            duration_ms=duration,
            response_size=response.calculate_content_length()
        )
    
    return response


@api_bp.errorhandler(ValidationError)
def handle_validation_error(error: ValidationError):
    """Handle validation errors."""
    if hasattr(request, 'request_id'):
        request_logger.log_request_error(request.request_id, error, 400)
    
    return jsonify(error.to_dict()), 400


@api_bp.errorhandler(DatabaseConnectionError)
def handle_database_error(error: DatabaseConnectionError):
    """Handle database connection errors."""
    if hasattr(request, 'request_id'):
        request_logger.log_request_error(request.request_id, error, 503)
    
    return jsonify(error.to_dict()), 503


@api_bp.errorhandler(AtlasSearchError)
def handle_atlas_search_error(error: AtlasSearchError):
    """Handle Atlas Search errors."""
    status_code = 500
    if error.error_code == 'INDEX_NOT_FOUND':
        status_code = 503
    elif error.error_code in ['VALIDATION_ERROR', 'INVALID_INPUT']:
        status_code = 400
    
    if hasattr(request, 'request_id'):
        request_logger.log_request_error(request.request_id, error, status_code)
    
    return jsonify(error.to_dict()), status_code


@api_bp.errorhandler(Exception)
def handle_general_error(error: Exception):
    """Handle general exceptions."""
    if hasattr(request, 'request_id'):
        request_logger.log_request_error(request.request_id, error, 500)
    
    logger.error("Unhandled API error", error=str(error), exc_info=True)
    
    return jsonify({
        'error': 'InternalServerError',
        'message': 'An internal error occurred',
        'error_code': 'INTERNAL_ERROR'
    }), 500


@api_bp.route('/search', methods=['POST'])
def api_search():
    """API endpoint for customer duplicate search."""
    if limiter:
        limiter.limit("20 per minute")(api_search)
    
    request.start_time = time.time()
    
    try:
        # Validate request content type
        if not request.is_json:
            raise ValidationError("Content-Type must be application/json")
        
        # Get and validate request data
        request_data = request.get_json()
        if not request_data:
            raise ValidationError("No customer data provided")
        
        logger.info(
            "API duplicate search request",
            request_id=getattr(request, 'request_id', 'unknown'),
            search_fields=list(request_data.keys())
        )
        
        # Validate customer data
        validated_data = InputValidator.validate_customer_data(request_data)
        search_criteria = CustomerSearchCriteria.from_dict(validated_data)
        
        # Get duplicate detection service
        duplicate_service: DuplicateDetectionService = current_app.duplicate_service
        
        # Extract settings if provided
        settings = {}
        if 'settings' in request_data:
            settings = InputValidator.validate_search_settings(request_data['settings'])
        
        # Perform duplicate detection
        result = duplicate_service.find_duplicates(
            search_criteria=search_criteria,
            settings=settings,
            exclude_customer_id=request_data.get('exclude_id')
        )
        
        # Convert to API response format
        response_data = result.to_dict()
        
        logger.info(
            "API duplicate search completed",
            request_id=getattr(request, 'request_id', 'unknown'),
            duplicates_found=len(result.duplicates),
            search_time=result.search_time_seconds
        )
        
        return jsonify(response_data)
        
    except ValidationError as e:
        raise  # Will be handled by error handler
    except Exception as e:
        logger.error(
            "API search failed",
            request_id=getattr(request, 'request_id', 'unknown'),
            error=str(e),
            exc_info=True
        )
        raise


@api_bp.route('/customers/search', methods=['POST'])
def api_customer_search():
    """API endpoint for general customer search (non-duplicate)."""
    if limiter:
        limiter.limit("30 per minute")(api_customer_search)
    
    request.start_time = time.time()
    
    try:
        # Validate request
        if not request.is_json:
            raise ValidationError("Content-Type must be application/json")
        
        request_data = request.get_json()
        if not request_data:
            raise ValidationError("No search criteria provided")
        
        # Validate and create search criteria
        validated_data = InputValidator.validate_customer_data(request_data)
        search_criteria = CustomerSearchCriteria.from_dict(validated_data)
        
        # Get limit parameter
        limit = min(int(request_data.get('limit', 100)), 100)  # Cap at 100
        
        # Get duplicate detection service and search for customers
        duplicate_service: DuplicateDetectionService = current_app.duplicate_service
        customers = duplicate_service.find_customers(search_criteria, limit)
        
        # Convert to response format
        response_data = {
            'customers': [customer.to_dict() for customer in customers],
            'total': len(customers),
            'search_criteria': search_criteria.to_dict()
        }
        
        return jsonify(response_data)
        
    except Exception as e:
        logger.error("Customer search failed", error=str(e), exc_info=True)
        raise


@api_bp.route('/customers/<customer_id>', methods=['GET'])
def api_get_customer(customer_id: str):
    """API endpoint to get customer by ID."""
    if limiter:
        limiter.limit("50 per minute")(lambda: None)
    
    try:
        # Get duplicate detection service and find customer
        duplicate_service: DuplicateDetectionService = current_app.duplicate_service
        customer = duplicate_service.get_customer_by_id(customer_id)
        
        if not customer:
            return jsonify({
                'error': 'CustomerNotFound',
                'message': 'Customer not found',
                'error_code': 'NOT_FOUND'
            }), 404
        
        return jsonify({
            'customer': customer.to_dict()
        })
        
    except ValidationError as e:
        raise
    except Exception as e:
        logger.error("Failed to get customer", customer_id=customer_id, error=str(e))
        raise


@api_bp.route('/customers/<customer_id>/duplicates', methods=['GET'])
def api_get_customer_duplicates(customer_id: str):
    """API endpoint to find duplicates for a specific customer."""
    if limiter:
        limiter.limit("10 per minute")(lambda: None)
    
    try:
        # Get duplicate detection service and find customer
        duplicate_service: DuplicateDetectionService = current_app.duplicate_service
        customer = duplicate_service.get_customer_by_id(customer_id)
        
        if not customer:
            return jsonify({
                'error': 'CustomerNotFound',
                'message': 'Customer not found',
                'error_code': 'NOT_FOUND'
            }), 404
        
        # Create search criteria from customer data
        search_criteria = CustomerSearchCriteria(
            first_name=customer.first_name,
            last_name=customer.last_name,
            email=customer.email,
            phone=customer.phone,
            address=customer.address
        )
        
        # Find duplicates, excluding the original customer
        result = duplicate_service.find_duplicates(
            search_criteria=search_criteria,
            exclude_customer_id=customer_id
        )
        
        response_data = result.to_dict()
        response_data['source_customer'] = customer.to_dict()
        
        return jsonify(response_data)
        
    except Exception as e:
        logger.error("Failed to find customer duplicates", customer_id=customer_id, error=str(e))
        raise


@api_bp.route('/health', methods=['GET'])
def api_health():
    """API health check endpoint."""
    try:
        # Get duplicate detection service and check system health
        duplicate_service: DuplicateDetectionService = current_app.duplicate_service
        health_status = duplicate_service.test_system_health()
        
        # Determine HTTP status code based on health
        if health_status['overall_status'] == 'healthy':
            status_code = 200
        elif health_status['overall_status'] == 'degraded':
            status_code = 200  # Still operational
        else:
            status_code = 503
        
        # Add basic system info
        health_status.update({
            'timestamp': time.time(),
            'version': getattr(current_app, 'version', '2.0.0'),
            'environment': current_app.config.get('FLASK_ENV', 'unknown')
        })
        
        return jsonify(health_status), status_code
        
    except Exception as e:
        logger.error("Health check failed", error=str(e))
        return jsonify({
            'overall_status': 'error',
            'error': str(e),
            'timestamp': time.time()
        }), 500


@api_bp.route('/stats', methods=['GET'])
def api_stats():
    """API endpoint for system statistics."""
    if limiter:
        limiter.limit("20 per minute")(lambda: None)
    
    try:
        # Get duplicate detection service and system statistics
        duplicate_service: DuplicateDetectionService = current_app.duplicate_service
        stats = duplicate_service.get_statistics()
        
        # Add metadata
        stats.update({
            'timestamp': time.time(),
            'generated_at': time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())
        })
        
        return jsonify(stats)
        
    except Exception as e:
        logger.error("Failed to get statistics", error=str(e))
        return jsonify({
            'error': 'Failed to retrieve statistics',
            'timestamp': time.time()
        }), 500


@api_bp.route('/settings/validate', methods=['POST'])
def api_validate_settings():
    """API endpoint to validate settings."""
    if limiter:
        limiter.limit("30 per minute")(lambda: None)
    
    try:
        if not request.is_json:
            raise ValidationError("Content-Type must be application/json")
        
        settings_data = request.get_json()
        if not settings_data:
            raise ValidationError("No settings data provided")
        
        # Validate settings
        validated_settings = InputValidator.validate_search_settings(settings_data)
        
        return jsonify({
            'valid': True,
            'validated_settings': validated_settings,
            'message': 'Settings are valid'
        })
        
    except ValidationError as e:
        return jsonify({
            'valid': False,
            'error': e.message,
            'error_code': e.error_code
        }), 400
    except Exception as e:
        logger.error("Settings validation failed", error=str(e))
        raise


@api_bp.route('/execute-query', methods=['POST'])
def execute_atlas_search_query():
    """Execute Atlas Search aggregation pipeline for demo mode with enhanced metadata."""
    if not current_app.db_service or not current_app.db_service._client:
        return jsonify({
            'error': 'Database not connected',
            'message': 'Atlas Search is not available'
        }), 503
    
    try:
        import time
        
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No JSON data provided'}), 400
        
        pipeline = data.get('pipeline')
        if not pipeline:
            return jsonify({'error': 'No pipeline provided'}), 400
            
        include_explain = data.get('include_explain', False)
        
        # Execute with enhanced Atlas Search method
        start_time = time.time()
        
        result_data = current_app.db_operations.atlas_search_with_explain(
            pipeline=pipeline,
            collection_name=None,  # This will use the configured collection name
            timeout_ms=30000,  # 30 second timeout
            include_explain=include_explain,
            include_metadata=True  # Always include metadata for API demo mode
        )
        
        client_execution_time = time.time() - start_time
        
        # Extract Atlas Search execution time if available
        atlas_execution_time_ms = result_data['execution_stats'].get('execution_time_ms')
        atlas_execution_time_seconds = (atlas_execution_time_ms / 1000.0) if atlas_execution_time_ms else None
        
        return jsonify({
            'success': True,
            'results': result_data['results'],
            'count': len(result_data['results']),
            'pipeline': pipeline,
            'metadata': {
                'client_execution_time': round(client_execution_time, 3),
                'atlas_execution_time': round(atlas_execution_time_seconds, 3) if atlas_execution_time_seconds else None,
                'atlas_execution_time_ms': atlas_execution_time_ms,
                'total_docs_examined': result_data['execution_stats'].get('total_docs_examined', 0),
                'result_count': len(result_data['results']),
                'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
                'query_type': 'atlas_search',
                'concurrent_execution': True
            },
            'search_metadata': result_data.get('search_metadata', {}),
            'execution_stats': result_data.get('execution_stats', {}),
            'explain_plan': result_data.get('explain_plan') if include_explain else None
        }), 200
        
    except Exception as e:
        logger.error(f"Atlas Search query execution failed: {e}", exc_info=True)
        return jsonify({
            'error': 'Query execution failed',
            'message': str(e)
        }), 500


@api_bp.route('/templates', methods=['GET'])
def api_get_templates():
    """API endpoint to get template consumers for quick selection."""
    try:
        # Import here to avoid circular imports
        from ..web.routes import get_template_consumers
        
        templates = get_template_consumers()
        
        # Convert ObjectId to string for JSON serialization
        for template in templates:
            if '_id' in template:
                template['_id'] = str(template['_id'])
        
        logger.info(f"Templates API called, returned {len(templates)} templates")
        
        return jsonify({
            'templates': templates,
            'count': len(templates)
        })
        
    except Exception as e:
        logger.error(f"Templates API failed: {e}", exc_info=True)
        return jsonify({
            'error': 'Failed to get templates',
            'message': str(e)
        }), 500
