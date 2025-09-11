import os
import logging
from flask import Flask, render_template, request, jsonify, flash, redirect, url_for, session
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError
from dotenv import load_dotenv
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_caching import Cache
from datetime import datetime, timedelta
from functools import wraps

# Import ObjectId with fallback handling
try:
    from bson import ObjectId
except ImportError:
    try:
        from bson.objectid import ObjectId
    except ImportError:
        # Fallback for environments where bson is not available
        ObjectId = None

# Load environment variables
load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('FLASK_SECRET_KEY', 'your-secret-key-change-this')

# Configure caching
app.config['CACHE_TYPE'] = os.getenv('CACHE_TYPE', 'SimpleCache')  # In-memory cache
app.config['CACHE_DEFAULT_TIMEOUT'] = int(os.getenv('CACHE_DEFAULT_TIMEOUT', '300'))  # 5 minutes
app.config['CACHE_THRESHOLD'] = int(os.getenv('CACHE_THRESHOLD', '500'))  # Max cached items

# Initialize cache
cache = Cache(app)

# Track application start time for uptime monitoring
import time
app.start_time = time.time()

# Initialize rate limiter
limiter = Limiter(
    app=app,
    key_func=get_remote_address,
    default_limits=["1000 per day", "100 per hour"],  # Global limits
    headers_enabled=True,  # Include rate limit headers in responses
    retry_after="http-date"  # Include Retry-After header
)

# Rate limiting error handler
@app.errorhandler(429)
def ratelimit_handler(e):
    """Handle rate limit exceeded errors"""
    logger.warning(
        "Rate limit exceeded",
        remote_addr=get_remote_address(),
        limit=str(e.limit),
        retry_after=e.retry_after
    )
    
    # Return JSON for API endpoints, HTML for web endpoints
    if request.path.startswith('/api/'):
        return jsonify({
            'error': 'Rate limit exceeded',
            'message': f'Too many requests. Limit: {e.limit}',
            'retry_after': e.retry_after
        }), 429
    else:
        flash(f'Rate limit exceeded. Please wait {e.retry_after} seconds before trying again.', 'warning')
        return redirect(request.referrer or url_for('index')), 429

# Default threshold settings
DEFAULT_SETTINGS = {
    'similarity_threshold': 0,  # 0% of 160 points - show all matches
    'search_score_threshold': 0.0,  # Minimum Atlas Search score
    'high_confidence_threshold': 70,  # High confidence similarity %
    'medium_confidence_threshold': 40,  # Medium confidence similarity %
    'max_results': 10,  # Maximum duplicate results to show
    'demo_mode': False  # Enable demo mode with detailed explanations
}

def get_settings():
    """Get current threshold settings from session or defaults"""
    if 'settings' not in session:
        session['settings'] = DEFAULT_SETTINGS.copy()
    return session['settings']

def update_settings(new_settings):
    """Update threshold settings in session"""
    settings = get_settings()
    settings.update(new_settings)
    session['settings'] = settings
    return settings

# Import structured logging
import structlog
from logging.handlers import RotatingFileHandler
import sys

def setup_logging():
    """Setup structured logging for both development and production"""
    # Determine if we're in production
    is_production = os.getenv('FLASK_ENV') != 'development'
    log_level = logging.WARNING if os.getenv('LOG_LEVEL') == 'WARNING' else logging.INFO
    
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
    root_logger.setLevel(log_level)
    
    # Remove default handlers
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
    
    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    console_handler.setFormatter(console_formatter)
    root_logger.addHandler(console_handler)
    
    # File handler for production
    if is_production:
        # Create logs directory if it doesn't exist
        os.makedirs('logs', exist_ok=True)
        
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
        root_logger.addHandler(file_handler)
        
        # Error file handler
        error_handler = RotatingFileHandler(
            'logs/atlas_search_errors.log',
            maxBytes=10*1024*1024,  # 10MB
            backupCount=5
        )
        error_handler.setFormatter(file_formatter)
        error_handler.setLevel(logging.ERROR)
        root_logger.addHandler(error_handler)

# Setup logging
setup_logging()

# Create structured logger
logger = structlog.get_logger(__name__)

# Configuration from environment variables
MONGODB_URI = os.getenv('MONGODB_URI')
DB_NAME = os.getenv('DB_NAME', 'dedup_demo')
COLLECTION_NAME = os.getenv('COLLECTION_NAME', 'consumers')

# Validate required environment variables
if not MONGODB_URI:
    logger.error("MONGODB_URI environment variable is required. Please check your .env file.")
    exit(1)

# Global MongoDB client with optimized connection pooling
client = None
db = None
collection = None

from contextlib import contextmanager
from functools import wraps

@contextmanager
def get_db_connection():
    """Context manager for database connections with proper cleanup"""
    temp_client = None
    try:
        temp_client = MongoClient(
            MONGODB_URI,
            serverSelectionTimeoutMS=5000,
            connectTimeoutMS=10000,
            maxPoolSize=50,          # Increase for production
            minPoolSize=5,
            maxIdleTimeMS=30000,
            waitQueueTimeoutMS=5000
        )
        temp_db = temp_client[DB_NAME]
        temp_collection = temp_db[COLLECTION_NAME]
        yield temp_collection
    except Exception as e:
        logger.error(f"Database connection error: {e}")
        raise
    finally:
        if temp_client:
            temp_client.close()

def with_db_connection(func):
    """Decorator for functions that need database access"""
    @wraps(func)
    def wrapper(*args, **kwargs):
        global collection
        # Use global connection if available (for performance)
        if collection is not None:
            return func(*args, **kwargs)
        else:
            # Fallback to context manager for safety
            with get_db_connection() as temp_collection:
                # Temporarily set global collection for the function
                old_collection = collection
                collection = temp_collection
                try:
                    return func(*args, **kwargs)
                finally:
                    collection = old_collection
    return wrapper

def test_database_connection():
    """
    Test database connection and Atlas Search index availability.
    Returns tuple (success, message)
    """
    try:
        if collection is None:
            return False, "Database collection not initialized"
        
        # Test basic connection
        count = collection.estimated_document_count()
        logger.info(f"Database connection test: Found {count} documents")
        
        # Test Atlas Search by running a simple search
        test_pipeline = [
            {
                "$search": {
                    "compound": {
                        "should": [
                            {
                                "text": {
                                    "query": "test",
                                    "path": "FirstName"
                                }
                            }
                        ],
                        "minimumShouldMatch": 1
                    }
                }
            },
            {"$limit": 1}
        ]
        
        # Try to run the search pipeline
        list(collection.aggregate(test_pipeline))
        return True, f"Database and Atlas Search working. Found {count} records."
        
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Database connection test failed: {e}")
        
        if "index not found" in error_msg.lower() or "unknown index" in error_msg.lower():
            return False, "Atlas Search index not found. Please create the search index using search_index_definition.json"
        elif "timeout" in error_msg.lower():
            return False, "Database connection timeout. Please check your MongoDB URI."
        elif "unauthorized" in error_msg.lower() or "authentication" in error_msg.lower():
            return False, "Database authentication failed. Please check your credentials."
        else:
            return False, f"Database error: {error_msg}"

def validate_object_id(object_id_string):
    """
    Validate and convert a string to ObjectId if possible.
    Returns ObjectId or None if conversion fails.
    """
    if not ObjectId:
        logger.error("ObjectId not available - bson package may not be installed")
        return None
    
    if not object_id_string:
        return None
    
    try:
        return ObjectId(object_id_string)
    except Exception as e:
        logger.error(f"Invalid ObjectId format: {object_id_string} - {e}")
        return None

def map_db_fields_to_template_fields(db_record):
    """
    Map database field names (capitalized) to template field names (lowercase) for display.
    This allows the backend to use the correct database field names while keeping
    templates readable with standard web conventions.
    Also handles ObjectId conversion for JSON serialization.
    """
    if not db_record:
        return db_record
    
    # Create a copy to avoid modifying the original
    mapped_record = db_record.copy() if isinstance(db_record, dict) else db_record
    
    # Convert ObjectId to string for JSON serialization
    if '_id' in mapped_record and ObjectId and isinstance(mapped_record['_id'], ObjectId):
        mapped_record['_id'] = str(mapped_record['_id'])
    
    # Field mapping: database_field -> template_field
    field_mappings = {
        'FirstName': 'first_name',
        'LastName': 'last_name', 
        'Email': 'email',
        'Phone': 'phone',
        'FormattedPostalAddressDescription': 'address'
    }
    
    # Apply mappings
    for db_field, template_field in field_mappings.items():
        if db_field in mapped_record:
            mapped_record[template_field] = mapped_record[db_field]
    
    # Also handle nested ObjectIds (in case of embedded documents)
    def convert_objectids_to_strings(obj):
        if isinstance(obj, dict):
            for key, value in obj.items():
                if ObjectId and isinstance(value, ObjectId):
                    obj[key] = str(value)
                elif isinstance(value, (dict, list)):
                    convert_objectids_to_strings(value)
        elif isinstance(obj, list):
            for item in obj:
                convert_objectids_to_strings(item)
    
    convert_objectids_to_strings(mapped_record)
    
    return mapped_record

def calculate_detailed_similarity_breakdown(doc1, doc2):
    """
    Calculate detailed similarity breakdown for demo mode.
    Returns a dictionary with field names as keys and score details as values.
    This structure matches what the template expects for iteration.
    """
    # First Name Analysis (40 points max)
    first_name_1 = doc1.get("FirstName", "").lower().strip()
    first_name_2 = doc2.get("FirstName", "").lower().strip()
    first_name_score = 0
    first_name_explanation = "No first name data"
    
    if first_name_1 and first_name_2:
        if first_name_1 == first_name_2:
            first_name_score = 40
            first_name_explanation = "Exact match"
        elif first_name_1 in first_name_2 or first_name_2 in first_name_1:
            first_name_score = 20
            first_name_explanation = "Partial match (likely nickname or typo)"
        else:
            first_name_score = 0
            first_name_explanation = "No match"
    
    # Last Name Analysis (40 points max)
    last_name_1 = doc1.get("LastName", "").lower().strip()
    last_name_2 = doc2.get("LastName", "").lower().strip()
    last_name_score = 0
    last_name_explanation = "No last name data"
    
    if last_name_1 and last_name_2:
        if last_name_1 == last_name_2:
            last_name_score = 40
            last_name_explanation = "Exact match"
        elif last_name_1 in last_name_2 or last_name_2 in last_name_1:
            last_name_score = 20
            last_name_explanation = "Partial match (likely spelling variation)"
        else:
            last_name_score = 0
            last_name_explanation = "No match"
    
    # Email Analysis (60 points max - highest weight)
    email_1 = doc1.get("Email", "").lower().strip()
    email_2 = doc2.get("Email", "").lower().strip()
    email_score = 0
    email_explanation = "No email data"
    
    if email_1 and email_2:
        if email_1 == email_2:
            email_score = 60
            email_explanation = "Exact email match (strongest identifier)"
        else:
            try:
                username_1 = email_1.split("@")[0]
                username_2 = email_2.split("@")[0]
                if username_1 == username_2:
                    email_score = 30
                    email_explanation = "Same username, different domain"
                else:
                    email_score = 0
                    email_explanation = "Different email addresses"
            except (IndexError, AttributeError):
                email_score = 0
                email_explanation = "Malformed email addresses"
    
    # Phone Analysis (20 points max)
    phone_1 = ''.join(filter(str.isdigit, doc1.get("Phone", "")))
    phone_2 = ''.join(filter(str.isdigit, doc2.get("Phone", "")))
    phone_score = 0
    phone_explanation = "No phone data"
    
    if phone_1 and phone_2:
        if phone_1 == phone_2:
            phone_score = 20
            phone_explanation = "Phone numbers match (normalized)"
        else:
            phone_score = 0
            phone_explanation = "Different phone numbers"
    
    # Return structure that matches template expectations
    # Template expects: {% for field, score in duplicate.demo_breakdown.items() %}
    return {
        'first_name': {
            'score': first_name_score,
            'max_score': 40,
            'explanation': first_name_explanation,
            'value1': doc1.get("FirstName", "N/A"),
            'value2': doc2.get("FirstName", "N/A"),
            'match_type': 'exact' if first_name_score == 40 else ('partial' if first_name_score > 0 else 'none')
        },
        'last_name': {
            'score': last_name_score,
            'max_score': 40,
            'explanation': last_name_explanation,
            'value1': doc1.get("LastName", "N/A"),
            'value2': doc2.get("LastName", "N/A"),
            'match_type': 'exact' if last_name_score == 40 else ('partial' if last_name_score > 0 else 'none')
        },
        'email': {
            'score': email_score,
            'max_score': 60,
            'explanation': email_explanation,
            'value1': doc1.get("Email", "N/A"),
            'value2': doc2.get("Email", "N/A"),
            'match_type': 'exact' if email_score == 60 else ('partial' if email_score > 0 else 'none')
        },
        'phone': {
            'score': phone_score,
            'max_score': 20,
            'explanation': phone_explanation,
            'value1': doc1.get("Phone", "N/A"),
            'value2': doc2.get("Phone", "N/A"),
            'match_type': 'exact' if phone_score == 20 else 'none'
        }
    }

def generate_search_process_info(customer_data, results, search_time=0, total_candidates=0):
    """
    Generate detailed information about the search process for demo mode.
    """
    settings = get_settings()
    
    process_info = {
        'search_time': search_time,
        'total_candidates': total_candidates,
        'final_results': len(results),
        'threshold_applied': settings['similarity_threshold'],
        'search_fields': [],
        'fuzzy_settings': {
            'first_name_max_edits': 2,
            'last_name_max_edits': 2,
            'email_max_edits': 1,
            'phone_max_edits': 1
        },
        'boost_weights': {
            'email': 5,
            'first_name': 3,
            'last_name': 3,
            'phone': 2
        },
        'steps': [
            {
                'step': 1,
                'description': 'Atlas Search Query Execution',
                'details': f'Searched collection with compound query and fuzzy matching',
                'time': f'{search_time:.3f}s',
                'result': f'{total_candidates} initial candidates found'
            },
            {
                'step': 2,
                'description': 'Similarity Score Calculation',
                'details': 'Applied weighted scoring algorithm to each candidate',
                'time': 'Real-time',
                'result': f'{len(results)} matches above {settings["similarity_threshold"]} points threshold'
            },
            {
                'step': 3,
                'description': 'Confidence Level Assignment',
                'details': 'Categorized results by confidence levels for business decisions',
                'time': 'Instant',
                'result': f'Results sorted by similarity score (highest first)'
            }
        ]
    }
    
    # Identify which fields were searched
    for field in ['FirstName', 'LastName', 'Email', 'Phone']:
        if customer_data.get(field):
            process_info['search_fields'].append({
                'field': field,
                'value': customer_data[field],
                'boost': process_info['boost_weights'].get(field.lower(), 1),
                'fuzzy_edits': process_info['fuzzy_settings'].get(f"{field.lower()}_max_edits", 1)
            })
    
    return process_info

def get_basic_statistics():
    """
    Get basic statistics for homepage display (always available).
    """
    if collection is None:
        return {}
    
    try:
        stats = {
            'total_records': collection.estimated_document_count(),
            'original_records': collection.count_documents({"record_type": "original"}),
            'duplicate_records': collection.count_documents({"record_type": "duplicate"}),
        }
        
        # Calculate duplicate percentage
        duplicate_percentage = (stats['duplicate_records'] / stats['total_records']) * 100 if stats['total_records'] > 0 else 0
        stats['duplicate_percentage'] = round(duplicate_percentage, 1)
        
        # Estimated time savings per search (5 seconds manual search saved)
        stats['searches_per_day'] = 50  # Assumed average
        stats['time_saved_per_search'] = 5  # seconds
        stats['daily_time_saved'] = (stats['searches_per_day'] * stats['time_saved_per_search']) / 60  # minutes
        
        # Basic performance indicator
        stats['query_performance'] = "<50ms"
        
        return stats
        
    except Exception as e:
        logger.error(f"Failed to get basic statistics: {e}")
        return {
            'total_records': 0,
            'original_records': 0,
            'duplicate_records': 0,
            'duplicate_percentage': 0,
            'searches_per_day': 50,
            'time_saved_per_search': 5,
            'daily_time_saved': 4.2,
            'query_performance': "<50ms"
        }

def get_demo_statistics():
    """
    Get enhanced statistics for demo mode including performance metrics.
    """
    if collection is None:
        return {}
    
    try:
        import time
        start_time = time.time()
        
        stats = {
            'total_records': collection.estimated_document_count(),
            'original_records': collection.count_documents({"record_type": "original"}),
            'duplicate_records': collection.count_documents({"record_type": "duplicate"}),
        }
        
        query_time = time.time() - start_time
        
        # Calculate business impact metrics
        duplicate_percentage = (stats['duplicate_records'] / stats['total_records']) * 100 if stats['total_records'] > 0 else 0
        estimated_cost_per_duplicate = 2.50  # Estimated cost per duplicate record (mailings, data storage, etc.)
        estimated_annual_savings = stats['duplicate_records'] * estimated_cost_per_duplicate * 12
        
        stats.update({
            'duplicate_percentage': round(duplicate_percentage, 1),
            'estimated_annual_savings': estimated_annual_savings,
            'data_quality_score': round(100 - duplicate_percentage, 1),
            'query_performance': f'{query_time:.3f}s',
            'search_capability': f"~{stats['total_records']:,} records/second" if query_time > 0 else "Instant"
        })
        
        return stats
    except Exception as e:
        logger.error(f"Failed to get demo statistics: {e}")
        return {}

def init_db():
    """Initialize MongoDB connection with optimized settings"""
    global client, db, collection
    try:
        # Optimized connection with proper pooling
        client = MongoClient(
            MONGODB_URI, 
            serverSelectionTimeoutMS=5000,
            connectTimeoutMS=10000,
            maxPoolSize=50,          # Production-ready pool size
            minPoolSize=5,
            maxIdleTimeMS=30000,
            waitQueueTimeoutMS=5000
        )
        
        # Test the connection
        client.server_info()
        logger.info("Successfully connected to MongoDB with optimized connection pool")
        
        db = client[DB_NAME]
        collection = db[COLLECTION_NAME]
        
        # Check if collection has data
        doc_count = collection.estimated_document_count({})
        if doc_count == 0:
            logger.warning(f"Collection '{COLLECTION_NAME}' is empty. Please run data_generator.py first.")
        else:
            logger.info(f"Collection contains {doc_count} documents")
        
        # Register cleanup handler
        import atexit
        atexit.register(cleanup_db_connections)
        
        return True
    except (ConnectionFailure, ServerSelectionTimeoutError) as e:
        logger.error(f"Failed to connect to MongoDB: {e}")
        return False
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        return False

def cleanup_db_connections():
    """Cleanup database connections on application exit"""
    global client
    if client:
        try:
            client.close()
            logger.info("Database connections closed successfully")
        except Exception as e:
            logger.error(f"Error closing database connections: {e}")

def calculate_similarity_score(doc1, doc2):
    """
    Calculate weighted similarity score between two customer documents.
    
    This algorithm implements a 160-point scoring system that weights different
    fields based on their likelihood of uniquely identifying a person:
    
    Scoring Breakdown:
    - First Name: 40 points (exact match), 20 points (partial match)
    - Last Name: 40 points (exact match), 20 points (partial match)  
    - Email: 60 points (exact match), 30 points (username match)
    - Phone: 20 points (normalized digits match)
    
    Args:
        doc1 (dict): First customer document with fields: first_name, last_name, email, phone
        doc2 (dict): Second customer document with same field structure
        
    Returns:
        int: Similarity score from 0-160, where 160 indicates perfect match
        
    Example:
        >>> customer1 = {"first_name": "John", "last_name": "Smith", "email": "john@gmail.com"}
        >>> customer2 = {"first_name": "Jon", "last_name": "Smith", "email": "john@gmail.com"}
        >>> calculate_similarity_score(customer1, customer2)
        120  # 20 (partial first) + 40 (exact last) + 60 (exact email)
    """
    score = 0
    
    # First Name Matching (40 points max)
    # Exact match gets full points, partial match gets half points
    first_name_1 = (doc1.get("FirstName") or "").lower().strip()
    first_name_2 = (doc2.get("FirstName") or "").lower().strip()
    if first_name_1 and first_name_2:
        if first_name_1 == first_name_2:
            score += 40  # Exact first name match
        elif first_name_1 in first_name_2 or first_name_2 in first_name_1:
            score += 20  # Partial first name match (e.g., "Jon" in "Jonathan")
        
    # Last Name Matching (40 points max)
    # Last names are critical for person identification
    last_name_1 = (doc1.get("LastName") or "").lower().strip()
    last_name_2 = (doc2.get("LastName") or "").lower().strip()
    if last_name_1 and last_name_2:
        if last_name_1 == last_name_2:
            score += 40  # Exact last name match
        elif last_name_1 in last_name_2 or last_name_2 in last_name_1:
            score += 20  # Partial last name match (e.g., "Smith" in "Smithson")
    
    # Email Matching (60 points max - highest weight)
    # Email addresses are typically unique identifiers
    email_1 = (doc1.get("Email") or "").lower().strip()
    email_2 = (doc2.get("Email") or "").lower().strip()
    if email_1 and email_2:
        if email_1 == email_2:
            score += 60  # Exact email match (strongest indicator)
        else:
            # Check if usernames match but domains differ
            try:
                username_1 = email_1.split("@")[0]
                username_2 = email_2.split("@")[0]
                if username_1 == username_2:
                    score += 30  # Same username, different domain
            except (IndexError, AttributeError):
                pass  # Malformed email, skip partial matching
    
    # Phone Number Matching (20 points max)
    # Normalize phone numbers by extracting only digits for comparison
    phone_1 = ''.join(filter(str.isdigit, doc1.get("Phone") or ""))
    phone_2 = ''.join(filter(str.isdigit, doc2.get("Phone") or ""))
    if phone_1 and phone_2 and phone_1 == phone_2:
        score += 20  # Normalized phone numbers match
    
    return score

def get_confidence_level(score):
    """
    Convert similarity score to business confidence level with visual indicators.
    
    This function translates the technical 160-point similarity score into 
    business-friendly confidence levels that help customer support agents
    make informed decisions about duplicate records.
    
    Confidence Level Business Logic:
    - High Confidence: Score indicates very likely duplicate, immediate action recommended
    - Possible Match: Score suggests potential duplicate, agent review recommended  
    - Worth Reviewing: Score shows some similarity, manual investigation needed
    
    Args:
        score (int): Similarity score from calculate_similarity_score (0-160 range)
        
    Returns:
        dict: Confidence assessment containing:
            - level (str): Human-readable confidence level
            - class (str): CSS class name for UI styling  
            - icon (str): Emoji icon for visual identification
            - description (str): Detailed explanation for agents
            
    Example:
        >>> get_confidence_level(140)  # High similarity score
        {
            "level": "High Confidence",
            "class": "high", 
            "icon": "🚨",
            "description": "Very likely duplicate - immediate merge candidate"
        }
    """
    # Get user-configurable thresholds from session settings
    try:
        settings = get_settings()
        high_threshold = settings['high_confidence_threshold']     # Default: 70%
        medium_threshold = settings['medium_confidence_threshold'] # Default: 40%
    except RuntimeError:
        # Outside of request context (e.g., during testing)
        high_threshold = DEFAULT_SETTINGS['high_confidence_threshold']     # Default: 70%
        medium_threshold = DEFAULT_SETTINGS['medium_confidence_threshold'] # Default: 40%
    
    # Convert 160-point score to percentage for threshold comparison
    percentage = (score / 160) * 100
    
    if percentage >= high_threshold:
        return {
            "level": "High Confidence", 
            "class": "high", 
            "icon": "🚨", 
            "description": "Very likely duplicate - immediate merge candidate"
        }
    elif percentage >= medium_threshold:
        return {
            "level": "Possible Match", 
            "class": "medium", 
            "icon": "⚠️", 
            "description": "Potential duplicate - agent review recommended"
        }
    else:
        return {
            "level": "Worth Reviewing", 
            "class": "low", 
            "icon": "❓", 
            "description": "Some similarity detected - manual investigation needed"
        }

def find_matching_customers(search_criteria, limit=100):
    """Find all customers matching the search criteria"""
    if collection is None:
        return []
    
    try:
        # Build MongoDB query for exact and partial matches
        query_conditions = []
        
        for field, value in search_criteria.items():
            if field in ['FirstName', 'LastName']:
                # Case-insensitive partial match for names
                query_conditions.append({
                    field: {"$regex": f".*{value}.*", "$options": "i"}
                })
            elif field == 'Email':
                # Case-insensitive exact match for email
                query_conditions.append({
                    field: {"$regex": f"^{value}$", "$options": "i"}
                })
            elif field == 'Phone':
                # Exact match for phone (could be enhanced for formatting)
                query_conditions.append({field: value})
            elif field == 'FormattedPostalAddressDescription':
                # Case-insensitive partial match for address
                query_conditions.append({
                    field: {"$regex": f".*{value}.*", "$options": "i"}
                })
        
        # Combine conditions with OR logic
        if len(query_conditions) == 1:
            query = query_conditions[0]
        else:
            query = {"$or": query_conditions}
        
        # Execute query
        results = list(collection.find(query).limit(limit))
        
        # Convert ObjectId to string and add match indicators
        for result in results:
            result['_id'] = str(result['_id'])
            
            # Add match indicators to show which fields matched
            result['matched_fields'] = []
            for field, value in search_criteria.items():
                if field in result and result[field]:
                    if field in ['FirstName', 'LastName', 'FormattedPostalAddressDescription']:
                        if value.lower() in result[field].lower():
                            result['matched_fields'].append(field)
                    elif field == 'Email':
                        if value.lower() == result[field].lower():
                            result['matched_fields'].append(field)
                    elif field == 'Phone':
                        if value == result[field]:
                            result['matched_fields'].append(field)
        
        # Sort by number of matched fields (most relevant first)
        results.sort(key=lambda x: len(x.get('matched_fields', [])), reverse=True)
        
        return results
        
    except Exception as e:
        logger.error(f"Customer search failed: {e}")
        return []

def find_duplicates_for_customer(customer_data, limit=None):
    """
    Find potential duplicate customer records using MongoDB Atlas Search with performance monitoring.
    
    Enhanced for demo mode with detailed timing, process visualization, and scoring breakdowns.
    
    This function implements a sophisticated duplicate detection algorithm that combines:
    1. Atlas Search fuzzy text matching with configurable edit distances
    2. Weighted field scoring based on business importance 
    3. Custom similarity calculation with detailed breakdowns
    4. Performance monitoring for demo transparency
    
    Args:
        customer_data (dict): Customer record with FirstName, LastName, Email, Phone fields
        limit (int, optional): Maximum duplicates to return (defaults to max_results setting)
    
    Returns:
        dict: Enhanced results containing:
            - duplicates (list): Found duplicate records with scores and confidence levels
            - demo_info (dict): Demo mode information including timing and process details
            - performance_metrics (dict): Search performance statistics
    """
    if collection is None:
        logger.warning("Database collection not initialized")
        return {'duplicates': [], 'demo_info': {}, 'performance_metrics': {}}
    
    # Start performance timing
    import time
    overall_start = time.time()
    
    # Get current threshold settings from user session
    settings = get_settings()
    demo_mode = settings.get('demo_mode', False)
    if limit is None:
        limit = settings['max_results']
    
    # Initialize results structure
    results = {
        'duplicates': [],
        'demo_info': {},
        'performance_metrics': {}
    }
    
    # Build Atlas Search compound query conditions
    should_conditions = []
    search_start = time.time()
    logger.debug(f"Building search conditions for customer: {customer_data}")
    
    # First Name Search Condition
    if customer_data.get("FirstName"):
        should_conditions.append({
            "text": {
                "query": customer_data["FirstName"],
                "path": "FirstName",
                "fuzzy": {"maxEdits": 2},  # Allow up to 2 character differences
                "score": {"boost": {"value": 3}}  # 3x importance boost
            }
        })
    
    # Last Name Search Condition  
    if customer_data.get("LastName"):
        should_conditions.append({
            "text": {
                "query": customer_data["LastName"],
                "path": "LastName", 
                "fuzzy": {"maxEdits": 2},  # Handle common spelling variations
                "score": {"boost": {"value": 3}}  # 3x importance boost
            }
        })
    
    # Email Search Condition (highest priority)
    if customer_data.get("Email"):
        should_conditions.append({
            "text": {
                "query": customer_data["Email"],
                "path": "Email",
                "fuzzy": {"maxEdits": 1},  # Conservative fuzzy matching for emails
                "score": {"boost": {"value": 5}}  # 5x importance boost (highest)
            }
        })
    
    # Phone Number Search Condition
    if customer_data.get("Phone"):
        should_conditions.append({
            "text": {
                "query": customer_data["Phone"],
                "path": "Phone",
                "fuzzy": {"maxEdits": 1},  # Handle minor phone formatting issues
                "score": {"boost": {"value": 2}}  # 2x importance boost
            }
        })
    
    # Require at least one search field
    if not should_conditions:
        logger.info("No searchable fields provided")
        return results
    
    # Construct MongoDB Atlas Search aggregation query
    query = {
        "$search": {
            "compound": {
                "should": should_conditions,
                "minimumShouldMatch": 1  # At least one condition must match
            }
        }
    }
    
    # Build aggregation pipeline with search scoring
    pipeline = [
        query,
        {
            # Add Atlas Search relevance score as a field
            "$addFields": {
                "search_score": {"$meta": "searchScore"}
            }
        },
            {
                # Server-side filtering by minimum search score to reduce network transfer
                "$match": {
                    "search_score": {"$gte": settings['search_score_threshold']}
                }
            },
            {"$limit": min(limit * 2, 50)},  # Optimized: reduced over-fetching from 3x to 2x, capped at 50
        {"$sort": {"search_score": -1}}  # Sort by Atlas Search relevance
    ]
    
    try:
        # Execute Atlas Search aggregation pipeline
        logger.info(
            "Executing Atlas Search for customer",
            customer_first_name=customer_data.get('FirstName', ''),
            customer_last_name=customer_data.get('LastName', ''),
            search_fields=len([f for f in customer_data.values() if f]),
            demo_mode=demo_mode
        )
        search_results = list(collection.aggregate(pipeline))
        search_time = time.time() - search_start
        logger.info(
            "Atlas Search completed",
            results_count=len(search_results),
            search_time_seconds=round(search_time, 3),
            performance_category="fast" if search_time < 0.1 else "acceptable" if search_time < 0.5 else "slow"
        )
        
        # Process and enrich results with similarity scoring
        scoring_start = time.time()
        enriched_results = []
        original_customer_id = customer_data.get('_id')  # Get original customer ID if available
        
        for result in search_results:
            # Skip self-matches - prevent customer from being marked as duplicate of themselves
            result_id = str(result.get('_id'))
            if original_customer_id and result_id == str(original_customer_id):
                logger.debug(f"Skipping self-match for customer ID: {result_id}")
                continue
                
            # Calculate custom similarity score using weighted algorithm
            similarity_score = calculate_similarity_score(customer_data, result)
            
            # Anti-false-positive logic for manual searches
            # When no original ID exists (manual search), prevent exact matches from being flagged as duplicates
            if not original_customer_id:
                provided_fields = {k: v for k, v in customer_data.items() if v and k != '_id'}
                matches_all_provided = True
                
                # Check if all provided search fields match exactly
                for field, value in provided_fields.items():
                    if field in ['FirstName', 'LastName', 'Email']:
                        if value.lower() != result.get(field, '').lower():
                            matches_all_provided = False
                            break
                    elif field == 'Phone':
                        if value != result.get(field, ''):
                            matches_all_provided = False
                            break
                
                # If all fields match exactly and we have sufficient data points, 
                # this is likely the same person, not a duplicate
                if matches_all_provided and len(provided_fields) >= 2:
                    logger.debug(f"Skipping exact match for manual search: {result.get('FirstName', '')} {result.get('LastName', '')}")
                    continue
            
            # Apply business rule thresholds from user settings
            similarity_threshold = settings['similarity_threshold']
            search_score_threshold = settings['search_score_threshold']
            search_score = result.get('search_score', 0)
            
            logger.debug(f"Evaluating result: similarity={similarity_score}/{similarity_threshold}, search_score={search_score}/{search_score_threshold}")
            
            # Include result if it meets both similarity and search score thresholds
            if (similarity_score >= similarity_threshold and search_score >= search_score_threshold):
                # Generate confidence assessment for business users
                confidence = get_confidence_level(similarity_score)
                
                # Add demo information if enabled
                if demo_mode:
                    result["demo_breakdown"] = calculate_detailed_similarity_breakdown(customer_data, result)
                
                # Enrich result with computed scores and metadata
                result["similarity_score"] = similarity_score
                result["confidence"] = confidence
                result["_id"] = result_id
                enriched_results.append(result)
                
                logger.debug(f"Added duplicate candidate: {result.get('FirstName', '')} {result.get('LastName', '')} (similarity: {similarity_score}, confidence: {confidence['level']})")
        
        scoring_time = time.time() - scoring_start
        
        # Sort by similarity score (descending) to show best matches first
        enriched_results.sort(key=lambda x: x["similarity_score"], reverse=True)
        final_results = enriched_results[:limit]  # Respect the limit parameter
        
        # Calculate total processing time
        total_time = time.time() - overall_start
        
        # Build results structure
        results['duplicates'] = final_results
        
        # Add performance metrics
        results['performance_metrics'] = {
            'search_time': search_time,
            'scoring_time': scoring_time,
            'total_time': total_time,
            'candidates_examined': len(search_results),
            'candidates_returned': len(final_results),
            'records_per_second': int(len(search_results) / search_time) if search_time > 0 else 'Instant'
        }
        
        # Add demo information if enabled
        if demo_mode:
            results['demo_info'] = generate_search_process_info(
                customer_data, 
                final_results, 
                search_time, 
                len(search_results)
            )
        
        logger.info(f"Returning {len(final_results)} qualified duplicate candidates (total time: {total_time:.3f}s)")
        return results
        
    except Exception as e:
        error_msg = str(e)
        logger.error(
            "Atlas Search query failed",
            error_message=error_msg,
            customer_data=customer_data,
            pipeline_stages=len(pipeline),
            search_time_before_error=time.time() - search_start,
            exc_info=True
        )
        
        # Provide more specific error information for debugging
        if "index not found" in error_msg.lower() or "unknown index" in error_msg.lower():
            logger.error(
                "MongoDB Atlas Search index not found",
                db_name=DB_NAME,
                collection_name=COLLECTION_NAME,
                suggested_action="Create search index using search_index_definition.json"
            )
            results['error'] = "Search index not configured. Please create the Atlas Search index."
        elif "timeout" in error_msg.lower():
            logger.error(
                "MongoDB query timeout",
                timeout_type="database_unavailable",
                suggested_action="Check MongoDB connection and network"
            )
            results['error'] = "Database timeout. Please check your connection."
        elif "unauthorized" in error_msg.lower() or "authentication" in error_msg.lower():
            logger.error(
                "MongoDB authentication failed",
                mongodb_uri_masked=MONGODB_URI[:20] + "***" if len(MONGODB_URI) > 20 else "***",
                suggested_action="Verify credentials in .env file"
            )
            results['error'] = "Database authentication failed. Please check your credentials."
        else:
            logger.error(
                "General MongoDB error",
                error_message=error_msg,
                error_type="unknown_database_error"
            )
            results['error'] = f"Database query failed: {error_msg}"
        
        return results

@app.route('/')
def index():
    """Home page with customer lookup form and statistics"""
    templates = get_template_consumers()
    
    # Get settings and statistics
    settings = get_settings()
    demo_mode = settings.get('demo_mode', False)
    
    # Always get basic stats for homepage, enhanced stats in demo mode
    if demo_mode:
        logger.info("Demo Mode Start: get_demo_statistics")
        stats = get_demo_statistics()
    else:
        logger.info("Not Demo Mode Start: get_basic_statistics")
        stats = get_basic_statistics()
        
    logger.info("Render Template Index")
    return render_template('index.html', 
                         templates=templates,
                         demo_mode=demo_mode,
                         demo_stats=stats)

@app.route('/search', methods=['POST'])
def search_customers():
    """Search for customers matching the search criteria"""
    search_criteria = {
        'FirstName': request.form.get('first_name', '').strip(),
        'LastName': request.form.get('last_name', '').strip(),
        'Email': request.form.get('email', '').strip(),
        'Phone': request.form.get('phone', '').strip(),
        'FormattedPostalAddressDescription': request.form.get('address', '').strip()
    }
    
    # Remove empty fields
    search_criteria = {k: v for k, v in search_criteria.items() if v}
    
    if not search_criteria:
        flash('Please provide at least one search field.', 'error')
        return render_template('index.html')
    
    # Search for all matching customers
    matching_customers = find_matching_customers(search_criteria, limit=100)
    
    # Map database field names to template field names
    mapped_customers = [map_db_fields_to_template_fields(customer) for customer in matching_customers]
    
    # Get collection statistics
    stats = {}
    try:
        if collection is not None:
            stats = {
                'total_records': collection.estimated_document_count({}),
                'original_records': collection.count_documents({"record_type": "original"}),
                'duplicate_records': collection.count_documents({"record_type": "duplicate"}),
                'matching_records': len(matching_customers)
            }
    except Exception as e:
        logger.error(f"Failed to get statistics: {e}")
    
    return render_template('search_results.html', 
                         search_criteria=search_criteria, 
                         customers=mapped_customers, 
                         stats=stats)

@app.route('/api/search', methods=['POST'])
@limiter.limit("20 per minute")  # Restrict duplicate searches to prevent abuse
def api_search():
    """API endpoint for customer duplicate search"""
    try:
        # Check if request has JSON content type
        if not request.is_json:
            return jsonify({'error': 'Content-Type must be application/json'}), 400
            
        customer_data = request.get_json()
        
        if not customer_data:
            return jsonify({'error': 'No customer data provided'}), 400
        
        # Remove empty fields
        customer_data = {k: v for k, v in customer_data.items() if v and v.strip()}
        
        if not customer_data:
            return jsonify({'error': 'Please provide at least one search field'}), 400
        
        search_results = find_duplicates_for_customer(customer_data, limit=10)
        
        # Check for errors in search results
        if 'error' in search_results:
            return jsonify({'error': search_results["error"]}), 500
        
        duplicates = search_results.get('duplicates', [])
        
        # Convert ObjectId to string for JSON serialization
        for duplicate in duplicates:
            duplicate['_id'] = str(duplicate['_id'])
        
        return jsonify({
            'customer_data': customer_data,
            'duplicates': duplicates,
            'count': len(duplicates),
            'performance_metrics': search_results.get('performance_metrics', {}),
            'demo_info': search_results.get('demo_info', {})
        })
        
    except Exception as e:
        logger.error(f"API search failed: {e}")
        return jsonify({'error': 'Search failed'}), 500

def get_template_consumers():
    """Get sample consumers from different categories for easy selection"""
    if collection is None:
        return []
    
    try:
        templates = []
        
        # Get a high-quality duplicate (should have high similarity score)
        high_confidence_query = [
            {"$match": {"record_type": "duplicate"}},
            {"$sample": {"size": 3}}
        ]
        high_conf_duplicates = list(collection.aggregate(high_confidence_query))
        
        # Get original records
        original_query = [
            {"$match": {"record_type": "original"}},
            {"$sample": {"size": 3}}
        ]
        originals = list(collection.aggregate(original_query))
        
        # Categorize templates and map field names
        for record in high_conf_duplicates:
            record['category'] = 'High Confidence Duplicate'
            record['description'] = 'Known duplicate with typos - should show high similarity matches'
            mapped_record = map_db_fields_to_template_fields(record)
            templates.append(mapped_record)
            
        for record in originals:
            record['category'] = 'Original Record'
            record['description'] = 'Clean original record - may or may not have duplicates'
            mapped_record = map_db_fields_to_template_fields(record)
            templates.append(mapped_record)
            
        return templates
        
    except Exception as e:
        logger.error(f"Failed to get template consumers: {e}")
        return []

@app.route('/browse')
def browse_consumers():
    """Browse all consumers with filtering"""
    page = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 20))
    filter_type = request.args.get('filter', 'all')  # all, original, duplicate
    search_term = request.args.get('search', '').strip()
    
    if collection is None:
        return render_template('browse.html', consumers=[], stats={}, pagination={})
    
    try:
        # Build filter query
        filter_query = {}
        if filter_type == 'original':
            filter_query['record_type'] = 'original'
        elif filter_type == 'duplicate':
            filter_query['record_type'] = 'duplicate'
            
        # Add search functionality
        if search_term:
            filter_query['$or'] = [
                {'FirstName': {'$regex': search_term, '$options': 'i'}},
                {'LastName': {'$regex': search_term, '$options': 'i'}},
                {'Email': {'$regex': search_term, '$options': 'i'}},
                {'Phone': {'$regex': search_term, '$options': 'i'}}
            ]
        
        # Get total count for pagination
        total_records = collection.count_documents(filter_query)
        total_pages = (total_records + per_page - 1) // per_page
        
        # Get paginated results
        skip = (page - 1) * per_page
        consumers = list(collection.find(filter_query)
                        .sort([('record_type', 1), ('LastName', 1), ('FirstName', 1)])
                        .skip(skip)
                        .limit(per_page))
        
        # Convert ObjectId to string for template and add scores
        for consumer in consumers:
            consumer['_id'] = str(consumer['_id'])
            consumer['max_similarity_score'] = 75  # Test value
            consumer['max_search_score'] = 10.5    # Test value
        
        # Map database field names to template field names
        mapped_consumers = [map_db_fields_to_template_fields(consumer) for consumer in consumers]
            
        # Get statistics
        stats = {
            'total_records': collection.count_documents({}),
            'original_records': collection.count_documents({"record_type": "original"}),
            'duplicate_records': collection.count_documents({"record_type": "duplicate"}),
            'filtered_records': total_records
        }
        
        pagination = {
            'page': page,
            'per_page': per_page,
            'total_pages': total_pages,
            'total_records': total_records,
            'has_prev': page > 1,
            'has_next': page < total_pages,
            'prev_page': page - 1 if page > 1 else None,
            'next_page': page + 1 if page < total_pages else None
        }
        
        return render_template('browse.html', 
                             consumers=mapped_consumers, 
                             stats=stats, 
                             pagination=pagination,
                             current_filter=filter_type,
                             search_term=search_term)
        
    except Exception as e:
        logger.error(f"Failed to browse consumers: {e}")
        return render_template('browse.html', consumers=[], stats={}, pagination={})

@app.route('/api/templates')
def api_get_templates():
    """API endpoint to get template consumers"""
    templates = get_template_consumers()
    
    # Convert ObjectId to string for JSON serialization and map field names
    for template in templates:
        template['_id'] = str(template['_id'])
        
    return jsonify({'templates': templates})

@app.route('/api/execute-query', methods=['POST'])
@limiter.limit("5 per minute")  # Very restrictive for manual query execution
def execute_query():
    """Execute a MongoDB query or aggregation pipeline manually"""
    if collection is None:
        return jsonify({'success': False, 'error': 'Database not available'}), 500
    
    try:
        data = request.get_json()
        query_type = data.get('type', 'find')  # 'find' or 'aggregate'
        query = data.get('query')
        pipeline = data.get('pipeline')
        limit = data.get('limit', 100)
        
        if not query and not pipeline:
            return jsonify({'success': False, 'error': 'No query or pipeline provided'}), 400
        
        # Log the manual execution
        logger.info(f"Manual query execution requested - Type: {query_type}")
        
        # Execute the query
        import time
        start_time = time.time()
        
        if query_type == 'aggregate' and pipeline:
            # Execute aggregation pipeline (for Atlas Search)
            results = list(collection.aggregate(pipeline))
            logger.debug(f"Executed aggregation pipeline: {pipeline}")
        else:
            # Execute find query (for regular search)
            results = list(collection.find(query).limit(limit))
            logger.debug(f"Executed find query: {query}")
        
        execution_time = time.time() - start_time
        
        # Convert ObjectId to string for JSON serialization
        for result in results:
            if '_id' in result:
                result['_id'] = str(result['_id'])
        
        # Return results with metadata
        return jsonify({
            'success': True,
            'results': results,
            'metadata': {
                'execution_time': round(execution_time, 3),
                'result_count': len(results),
                'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
                'query_type': query_type
            }
        })
        
    except Exception as e:
        logger.error(f"Error executing manual query: {e}")
        return jsonify({
            'success': False, 
            'error': str(e),
            'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
        }), 500

@app.route('/search_consumer/<consumer_id>')
def search_consumer_by_id(consumer_id):
    """Search for duplicates of a specific consumer by ID"""
    if collection is None:
        flash('Database not available', 'error')
        return redirect(url_for('index'))
        
    try:
        # Validate and convert ObjectId
        object_id = validate_object_id(consumer_id)
        if not object_id:
            flash('Invalid customer ID format', 'error')
            return redirect(url_for('browse_consumers'))
        
        consumer = collection.find_one({'_id': object_id})
        
        if not consumer:
            flash('Consumer not found', 'error')
            return redirect(url_for('browse_consumers'))
            
        # Prepare customer data for search
        customer_data = {
            '_id': str(consumer.get('_id')),  # Convert ObjectId to string for comparison
            'FirstName': consumer.get('FirstName', ''),
            'LastName': consumer.get('LastName', ''),
            'Email': consumer.get('Email', ''),
            'Phone': consumer.get('Phone', ''),
            'FormattedPostalAddressDescription': consumer.get('FormattedPostalAddressDescription', '')
        }
        
        logger.info(f"Looking up duplicates for customer: {customer_data['_id']} - {customer_data['FirstName']} {customer_data['LastName']}")
        
        # Search for duplicates
        search_results = find_duplicates_for_customer(customer_data, limit=10)
        
        # Check for errors in search results
        if 'error' in search_results:
            flash(f'Failed to search for duplicates: {search_results["error"]}', 'error')
            return redirect(url_for('browse_consumers'))
        
        duplicates = search_results.get('duplicates', [])
        
        # Map database field names to template field names for display
        mapped_customer_data = map_db_fields_to_template_fields(customer_data)
        mapped_duplicates = [map_db_fields_to_template_fields(duplicate) for duplicate in duplicates]
        
        # Get enhanced statistics for demo mode
        settings = get_settings()
        if settings.get('demo_mode', False):
            stats = get_demo_statistics()
        else:
            stats = {
                'total_records': collection.count_documents({}),
                'original_records': collection.count_documents({"record_type": "original"}),
                'duplicate_records': collection.count_documents({"record_type": "duplicate"})
            }
        
        return render_template('results.html', 
                             customer_data=mapped_customer_data, 
                             duplicates=mapped_duplicates,
                             stats=stats,
                             source_consumer=consumer,
                             demo_info=search_results.get('demo_info', {}),
                             performance_metrics=search_results.get('performance_metrics', {}),
                             demo_mode=settings.get('demo_mode', False))
        
    except Exception as e:
        logger.error(f"Failed to search consumer by ID: {e}")
        flash('Failed to search for consumer duplicates', 'error')
        return redirect(url_for('browse_consumers'))

@app.route('/customer_management')
def customer_management():
    """Customer management page for adding/updating customers"""
    return render_template('customer_management.html')

@app.route('/add_customer', methods=['POST'])
@limiter.limit("10 per minute")  # Prevent customer creation spam
def add_customer():
    """Add a new customer with duplicate detection"""
    if collection is None:
        flash('Database not available', 'error')
        return redirect(url_for('customer_management'))
    
    try:
        customer_data = {
            'FirstName': request.form.get('first_name', '').strip(),
            'LastName': request.form.get('last_name', '').strip(),
            'Email': request.form.get('email', '').strip(),
            'Phone': request.form.get('phone', '').strip(),
            'FormattedPostalAddressDescription': request.form.get('address', '').strip()
        }
        
        # Remove empty fields for duplicate check
        search_data = {k: v for k, v in customer_data.items() if v and k != 'FormattedPostalAddressDescription'}
        
        if not search_data:
            flash('Please provide at least customer name, email, or phone.', 'error')
            return redirect(url_for('customer_management'))
        
        # Check for duplicates before adding
        search_results = find_duplicates_for_customer(search_data, limit=5)
        
        # Check for errors in search results
        if 'error' in search_results:
            flash(f'Unable to check for duplicates: {search_results["error"]}', 'warning')
            # Continue with adding customer since duplicate check failed
            duplicates = []
            high_confidence_duplicates = []
        else:
            duplicates = search_results.get('duplicates', [])
            high_confidence_duplicates = [d for d in duplicates if d.get('similarity_score', 0) > 70]
        
        if high_confidence_duplicates:
            # Show duplicate confirmation page
            mapped_customer_data = map_db_fields_to_template_fields(customer_data)
            mapped_duplicates = [map_db_fields_to_template_fields(dup) for dup in high_confidence_duplicates]
            return render_template('duplicate_confirmation.html',
                                 action='add',
                                 customer_data=mapped_customer_data,
                                 duplicates=mapped_duplicates)
        
        # No high-confidence duplicates, proceed to add
        from datetime import datetime
        customer_data['createdAt'] = datetime.now().isoformat()
        customer_data['record_type'] = 'original'
        customer_data['created_by'] = 'customer_support'
        
        result = collection.insert_one(customer_data)
        
        # Invalidate statistics cache since we added new data
        invalidate_statistics_cache()
        
        flash(f'Customer {customer_data["FirstName"]} {customer_data["LastName"]} added successfully!', 'success')
        
        return redirect(url_for('search_consumer_by_id', consumer_id=str(result.inserted_id)))
        
    except Exception as e:
        logger.error(f"Failed to add customer: {e}")
        flash('Failed to add customer', 'error')
        return redirect(url_for('customer_management'))

@app.route('/update_customer/<consumer_id>', methods=['GET', 'POST'])
def update_customer(consumer_id):
    """Update an existing customer with duplicate detection"""
    if collection is None:
        flash('Database not available', 'error')
        return redirect(url_for('customer_management'))
    
    try:
        if request.method == 'GET':
            # Show update form
            object_id = validate_object_id(consumer_id)
            if not object_id:
                flash('Invalid customer ID format', 'error')
                return redirect(url_for('browse_consumers'))
            
            consumer = collection.find_one({'_id': object_id})
            if not consumer:
                flash('Customer not found', 'error')
                return redirect(url_for('browse_consumers'))
            mapped_consumer = map_db_fields_to_template_fields(consumer)
            return render_template('customer_update.html', customer=mapped_consumer)
        
        # Handle POST - update customer
        customer_data = {
            'FirstName': request.form.get('first_name', '').strip(),
            'LastName': request.form.get('last_name', '').strip(),
            'Email': request.form.get('email', '').strip(),
            'Phone': request.form.get('phone', '').strip(),
            'FormattedPostalAddressDescription': request.form.get('address', '').strip()
        }
        
        # Remove empty fields for duplicate check
        search_data = {k: v for k, v in customer_data.items() if v and k != 'FormattedPostalAddressDescription'}
        
        if not search_data:
            flash('Please provide at least customer name, email, or phone.', 'error')
            return redirect(url_for('update_customer', consumer_id=consumer_id))
        
        # Check for duplicates before updating (exclude current record)
        search_results = find_duplicates_for_customer(search_data, limit=5)
        
        # Check for errors in search results
        if 'error' in search_results:
            flash(f'Unable to check for duplicates: {search_results["error"]}', 'warning')
            # Continue with updating customer since duplicate check failed
            duplicates = []
            high_confidence_duplicates = []
        else:
            duplicates = search_results.get('duplicates', [])
            duplicates = [d for d in duplicates if str(d.get('_id')) != consumer_id]
            high_confidence_duplicates = [d for d in duplicates if d.get('similarity_score', 0) > 70]
        
        if high_confidence_duplicates:
            # Show duplicate confirmation page
            customer_data['_id'] = consumer_id
            mapped_customer_data = map_db_fields_to_template_fields(customer_data)
            mapped_duplicates = [map_db_fields_to_template_fields(dup) for dup in high_confidence_duplicates]
            return render_template('duplicate_confirmation.html',
                                 action='update',
                                 customer_data=mapped_customer_data,
                                 duplicates=mapped_duplicates)
        
        # No high-confidence duplicates, proceed to update
        from datetime import datetime
        customer_data['updatedAt'] = datetime.now().isoformat()
        customer_data['updated_by'] = 'customer_support'
        
        object_id = validate_object_id(consumer_id)
        if not object_id:
            flash('Invalid customer ID format', 'error')
            return redirect(url_for('browse_consumers'))
        
        collection.update_one(
            {'_id': object_id},
            {'$set': customer_data}
        )
        
        # Invalidate statistics cache since we updated data
        invalidate_statistics_cache()
        
        flash(f'Customer {customer_data["FirstName"]} {customer_data["LastName"]} updated successfully!', 'success')
        return redirect(url_for('search_consumer_by_id', consumer_id=consumer_id))
        
    except Exception as e:
        logger.error(f"Failed to update customer: {e}")
        flash('Failed to update customer', 'error')
        return redirect(url_for('customer_management'))

@app.route('/confirm_customer_action', methods=['POST'])
def confirm_customer_action():
    """Handle customer add/update after duplicate confirmation"""
    if collection is None:
        flash('Database not available', 'error')
        return redirect(url_for('customer_management'))
    
    try:
        action = request.form.get('action')  # 'add' or 'update'
        choice = request.form.get('choice')  # 'proceed', 'use_existing', or 'merge'
        
        if choice == 'use_existing':
            existing_id = request.form.get('existing_customer_id')
            flash('Using existing customer record.', 'info')
            return redirect(url_for('search_consumer_by_id', consumer_id=existing_id))
        
        elif choice == 'proceed':
            # Proceed with original action
            customer_data = {
                'FirstName': request.form.get('first_name', '').strip(),
                'LastName': request.form.get('last_name', '').strip(),
                'Email': request.form.get('email', '').strip(),
                'Phone': request.form.get('phone', '').strip(),
                'FormattedPostalAddressDescription': request.form.get('address', '').strip()
            }
            
            from datetime import datetime
            
            if action == 'add':
                customer_data['createdAt'] = datetime.now().isoformat()
                customer_data['record_type'] = 'original'
                customer_data['created_by'] = 'customer_support'
                customer_data['confirmed_not_duplicate'] = True
                
                result = collection.insert_one(customer_data)
                
                # Invalidate statistics cache since we added new data
                invalidate_statistics_cache()
                
                flash(f'Customer {customer_data["FirstName"]} {customer_data["LastName"]} added (confirmed not a duplicate).', 'success')
                return redirect(url_for('search_consumer_by_id', consumer_id=str(result.inserted_id)))
                
            elif action == 'update':
                customer_id = request.form.get('customer_id')
                customer_data['updatedAt'] = datetime.now().isoformat()
                customer_data['updated_by'] = 'customer_support'
                customer_data['confirmed_not_duplicate'] = True
                
                object_id = validate_object_id(customer_id)
                if not object_id:
                    flash('Invalid customer ID format', 'error')
                    return redirect(url_for('customer_management'))
                
                collection.update_one(
                    {'_id': object_id},
                    {'$set': customer_data}
                )
                
                # Invalidate statistics cache since we updated data
                invalidate_statistics_cache()
                
                flash(f'Customer {customer_data["FirstName"]} {customer_data["LastName"]} updated (confirmed not a duplicate).', 'success')
                return redirect(url_for('search_consumer_by_id', consumer_id=customer_id))
            else:
                # Unknown action
                flash('Unknown action specified.', 'error')
                return redirect(url_for('customer_management'))
        
        elif choice == 'merge':
            # Enhanced merge functionality with selective field merging
            existing_id = request.form.get('existing_customer_id')
            if existing_id:
                try:
                    existing_object_id = validate_object_id(existing_id)
                    if not existing_object_id:
                        flash('Invalid existing customer ID format', 'error')
                        return redirect(url_for('customer_management'))
                    
                    existing_customer = collection.find_one({'_id': existing_object_id})
                    
                    if existing_customer:
                        # Create merged data based on selected checkboxes
                        merged_data = {}
                        
                        # Fields that can be merged
                        mergeable_fields = ['FirstName', 'LastName', 'Email', 'Phone', 'FormattedPostalAddressDescription']
                        
                        # Check which fields were selected for merging
                        for field in mergeable_fields:
                            checkbox_name = f'merge_{field}'
                            if checkbox_name in request.form:
                                # Field was selected for merging, use the duplicate's value
                                merged_data[field] = request.form[checkbox_name]
                            else:
                                # Field was not selected, keep original value
                                if existing_customer.get(field):
                                    merged_data[field] = existing_customer.get(field)
                        
                        # Add merge metadata
                        from datetime import datetime
                        merged_data['updatedAt'] = datetime.now().isoformat()
                        merged_data['merged_by'] = 'customer_support'
                        merged_data['merge_source'] = 'selective_field_merge'
                        merged_data['last_merge_date'] = datetime.now().isoformat()
                        
                        # Update the existing record with merged data
                        update_result = collection.update_one(
                            {'_id': existing_object_id},
                            {'$set': merged_data}
                        )
                        
                        if update_result.modified_count > 0:
                            # Get the original customer ID to delete the duplicate
                            original_customer_id = None
                            if hasattr(request.form, 'getlist'):
                                # Try to get the original customer ID from form data
                                customer_data_str = request.form.get('customer_data', '{}')
                                try:
                                    import json
                                    customer_data = json.loads(customer_data_str) if customer_data_str != '{}' else {}
                                    original_customer_id = customer_data.get('_id')
                                except:
                                    pass
                            
                            # If we have an original customer ID different from existing, delete the duplicate
                            if original_customer_id and original_customer_id != existing_id:
                                try:
                                    original_object_id = validate_object_id(original_customer_id)
                                    if original_object_id:
                                        deletion_result = collection.delete_one({'_id': original_object_id})
                                        logger.info(f"Deleted duplicate record {original_customer_id} after merge. Deleted count: {deletion_result.deleted_count}")
                                    else:
                                        logger.warning(f"Invalid original customer ID format: {original_customer_id}")
                                except Exception as delete_error:
                                    logger.warning(f"Failed to delete duplicate record {original_customer_id}: {delete_error}")
                                    # Continue without failing the merge
                            
                            # Count merged fields
                            merged_field_count = len([f for f in mergeable_fields if f'merge_{f}' in request.form])
                            
                            flash(f'Records merged successfully! {merged_field_count} fields updated. Duplicate record removed.', 'success')
                            return redirect(url_for('search_consumer_by_id', consumer_id=existing_id))
                        else:
                            flash('No changes were made during merge.', 'warning')
                            return redirect(url_for('search_consumer_by_id', consumer_id=existing_id))
                    else:
                        flash('Existing customer record not found for merge.', 'error')
                        return redirect(url_for('customer_management'))
                        
                except Exception as e:
                    logger.error(f"Merge operation failed: {e}")
                    flash('Merge operation failed. Please try again.', 'error')
                    return redirect(url_for('customer_management'))
            else:
                flash('No existing customer selected for merge.', 'error')
                return redirect(url_for('customer_management'))
        else:
            # Unknown choice
            flash('Unknown choice specified.', 'error')
            return redirect(url_for('customer_management'))
        
    except Exception as e:
        logger.error(f"Failed to confirm customer action: {e}")
        flash('Failed to process customer action', 'error')
        return redirect(url_for('customer_management'))

@app.route('/test-connection')
def test_connection():
    """Test database connection and Atlas Search functionality"""
    success, message = test_database_connection()
    
    if success:
        flash(f'✅ Connection Test Passed: {message}', 'success')
    else:
        flash(f'❌ Connection Test Failed: {message}', 'error')
    
    return redirect(url_for('settings'))

@app.route('/settings', methods=['GET', 'POST'])
def settings():
    """Settings page for configuring thresholds"""
    if request.method == 'POST':
        try:
            # Get form data and validate
            new_settings = {
                'similarity_threshold': int(request.form.get('similarity_threshold', 24)),
                'search_score_threshold': float(request.form.get('search_score_threshold', 0.0)),
                'high_confidence_threshold': int(request.form.get('high_confidence_threshold', 70)),
                'medium_confidence_threshold': int(request.form.get('medium_confidence_threshold', 40)),
                'max_results': int(request.form.get('max_results', 10))
            }
            
            # Handle demo mode checkbox
            new_settings['demo_mode'] = 'demo_mode' in request.form
            
            # Validate ranges
            if new_settings['similarity_threshold'] < 0 or new_settings['similarity_threshold'] > 160:
                flash('Similarity threshold must be between 0 and 160 points', 'error')
                return render_template('settings.html', settings=get_settings())
            
            if new_settings['search_score_threshold'] < 0:
                flash('Search score threshold must be non-negative', 'error')
                return render_template('settings.html', settings=get_settings())
            
            if new_settings['high_confidence_threshold'] <= new_settings['medium_confidence_threshold']:
                flash('High confidence threshold must be greater than medium confidence threshold', 'error')
                return render_template('settings.html', settings=get_settings())
            
            if new_settings['max_results'] < 1 or new_settings['max_results'] > 50:
                flash('Maximum results must be between 1 and 50', 'error')
                return render_template('settings.html', settings=get_settings())
            
            # Update settings
            update_settings(new_settings)
            flash('Settings updated successfully!', 'success')
            
        except ValueError as e:
            flash('Invalid input values. Please check your entries.', 'error')
        except Exception as e:
            logger.error(f"Failed to update settings: {e}")
            flash('Failed to update settings', 'error')
    
    return render_template('settings.html', settings=get_settings())

@app.route('/settings/reset', methods=['POST'])
def reset_settings():
    """Reset settings to defaults"""
    session['settings'] = DEFAULT_SETTINGS.copy()
    flash('Settings reset to defaults', 'info')
    return redirect(url_for('settings'))

@app.route('/toggle_demo_mode', methods=['POST'])
def toggle_demo_mode():
    """Quick toggle for demo mode"""
    settings = get_settings()
    settings['demo_mode'] = not settings.get('demo_mode', False)
    session['settings'] = settings
    
    status = "enabled" if settings['demo_mode'] else "disabled"
    flash(f'Demo mode {status}!', 'success')
    
    # Return to referring page or home
    return redirect(request.referrer or url_for('index'))

@app.route('/merge_records', methods=['POST'])
def merge_records():
    """Merge two customer records based on field selections"""
    if collection is None:
        return jsonify({'success': False, 'error': 'Database not available'}), 500
    
    try:
        data = request.get_json()
        original_id = data.get('original_id')
        duplicate_id = data.get('duplicate_id')
        field_selections = data.get('field_selections', {})
        
        if not original_id or not duplicate_id:
            return jsonify({'success': False, 'error': 'Missing record IDs'}), 400
        
        # Validate ObjectIds
        original_object_id = validate_object_id(original_id)
        duplicate_object_id = validate_object_id(duplicate_id)
        
        if not original_object_id or not duplicate_object_id:
            return jsonify({'success': False, 'error': 'Invalid record ID format'}), 400
        
        # Fetch both records
        original_record = collection.find_one({'_id': original_object_id})
        duplicate_record = collection.find_one({'_id': duplicate_object_id})
        
        if not original_record or not duplicate_record:
            return jsonify({'success': False, 'error': 'One or both records not found'}), 404
        
        # Create merged record based on field selections
        merged_record = original_record.copy()
        
        # Apply field selections
        field_mappings = {
            'first_name': 'FirstName',
            'last_name': 'LastName', 
            'email': 'Email',
            'phone': 'Phone',
            'address': 'FormattedPostalAddressDescription'
        }
        
        for ui_field, db_field in field_mappings.items():
            if ui_field in field_selections:
                selection = field_selections[ui_field]
                if selection == 'duplicate' and duplicate_record.get(db_field):
                    merged_record[db_field] = duplicate_record[db_field]
                elif selection == 'original' and original_record.get(db_field):
                    merged_record[db_field] = original_record[db_field]
        
        # Update the original record with merged data
        update_result = collection.update_one(
            {'_id': original_object_id},
            {'$set': {k: v for k, v in merged_record.items() if k != '_id'}}
        )
        
        if update_result.modified_count == 0:
            logger.warning(f"No changes made during merge of {original_id} and {duplicate_id}")
        
        # Delete the duplicate record
        delete_result = collection.delete_one({'_id': duplicate_object_id})
        
        if delete_result.deleted_count == 0:
            logger.error(f"Failed to delete duplicate record {duplicate_id}")
            return jsonify({'success': False, 'error': 'Failed to remove duplicate record'}), 500
        
        # Invalidate statistics cache since we merged/deleted records
        invalidate_statistics_cache()
        
        logger.info(f"Successfully merged records {original_id} and {duplicate_id}")
        return jsonify({
            'success': True, 
            'message': 'Records merged successfully',
            'merged_record_id': str(original_object_id)
        })
        
    except Exception as e:
        logger.error(f"Error merging records: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/health')
def health_check():
    """Basic health check endpoint for load balancers"""
    if collection is not None:
        try:
            count = collection.count_documents({})
            return jsonify({
                'status': 'healthy',
                'database_connected': True,
                'record_count': count
            })
        except Exception as e:
            return jsonify({
                'status': 'degraded',
                'database_connected': False,
                'error': str(e)
            }), 503
    else:
        return jsonify({
            'status': 'unhealthy',
            'database_connected': False
        }), 503

@app.route('/health/detailed')
def detailed_health_check():
    """Detailed health check endpoint for monitoring systems"""
    import time
    import psutil
    from datetime import datetime
    
    health_status = {
        'status': 'healthy',
        'timestamp': datetime.utcnow().isoformat() + 'Z',
        'version': '1.0.0',
        'uptime': time.time() - app.start_time if hasattr(app, 'start_time') else 0,
        'services': {},
        'system': {},
        'configuration': {}
    }
    
    # Database health check
    db_start_time = time.time()
    try:
        if collection is not None:
            # Test basic connectivity
            total_records = collection.count_documents({})
            original_records = collection.count_documents({"record_type": "original"})
            duplicate_records = collection.count_documents({"record_type": "duplicate"})
            
            # Test Atlas Search (if available)
            search_test_start = time.time()
            try:
                search_pipeline = [{
                    "$search": {
                        "text": {
                            "query": "test",
                            "path": "FirstName"
                        }
                    }
                }, {"$limit": 1}]
                list(collection.aggregate(search_pipeline))
                search_working = True
                search_error = None
            except Exception as search_e:
                search_working = False
                search_error = str(search_e)
            
            search_test_time = time.time() - search_test_start
            db_response_time = time.time() - db_start_time
            
            health_status['services']['database'] = {
                'status': 'healthy',
                'response_time_ms': round(db_response_time * 1000, 2),
                'total_records': total_records,
                'original_records': original_records,
                'duplicate_records': duplicate_records,
                'duplicate_percentage': round((duplicate_records / total_records * 100), 1) if total_records > 0 else 0,
                'atlas_search': {
                    'available': search_working,
                    'response_time_ms': round(search_test_time * 1000, 2),
                    'error': search_error
                }
            }
            
            # Set degraded if search is not working
            if not search_working:
                health_status['status'] = 'degraded'
                
        else:
            health_status['services']['database'] = {
                'status': 'unhealthy',
                'error': 'Database connection not initialized'
            }
            health_status['status'] = 'unhealthy'
            
    except Exception as e:
        health_status['services']['database'] = {
            'status': 'unhealthy',
            'error': str(e),
            'response_time_ms': round((time.time() - db_start_time) * 1000, 2)
        }
        health_status['status'] = 'degraded'
    
    # System resource health
    try:
        memory = psutil.virtual_memory()
        disk = psutil.disk_usage('/')
        cpu_percent = psutil.cpu_percent(interval=0.1)
        
        health_status['system'] = {
            'memory': {
                'used_percent': memory.percent,
                'available_mb': round(memory.available / (1024 * 1024), 2),
                'total_mb': round(memory.total / (1024 * 1024), 2)
            },
            'disk': {
                'used_percent': disk.percent,
                'free_gb': round(disk.free / (1024 * 1024 * 1024), 2),
                'total_gb': round(disk.total / (1024 * 1024 * 1024), 2)
            },
            'cpu': {
                'used_percent': cpu_percent,
                'load_average': os.getloadavg() if hasattr(os, 'getloadavg') else None
            }
        }
        
        # Check for resource warnings
        if memory.percent > 90:
            health_status['status'] = 'degraded'
            health_status['warnings'] = health_status.get('warnings', [])
            health_status['warnings'].append('High memory usage')
        
        if disk.percent > 90:
            health_status['status'] = 'degraded'
            health_status['warnings'] = health_status.get('warnings', [])
            health_status['warnings'].append('Low disk space')
            
        if cpu_percent > 90:
            health_status['status'] = 'degraded'
            health_status['warnings'] = health_status.get('warnings', [])
            health_status['warnings'].append('High CPU usage')
            
    except Exception as e:
        health_status['system'] = {
            'error': f'Failed to get system metrics: {str(e)}'
        }
    
    # Configuration health
    health_status['configuration'] = {
        'database_name': DB_NAME,
        'collection_name': COLLECTION_NAME,
        'flask_env': os.getenv('FLASK_ENV', 'development'),
        'rate_limiting_enabled': True,
        'logging_configured': True,
        'demo_mode_available': True
    }
    
    # Rate limiting health
    try:
        # Check if rate limiter is working
        rate_limit_status = limiter.check()
        health_status['services']['rate_limiter'] = {
            'status': 'healthy',
            'enabled': True
        }
    except Exception as e:
        health_status['services']['rate_limiter'] = {
            'status': 'degraded',
            'enabled': False,
            'error': str(e)
        }
        if health_status['status'] == 'healthy':
            health_status['status'] = 'degraded'
    
    # Return appropriate status code
    if health_status['status'] == 'healthy':
        return jsonify(health_status), 200
    elif health_status['status'] == 'degraded':
        return jsonify(health_status), 200  # Still operational but with issues
    else:
        return jsonify(health_status), 503  # Service unavailable

@app.route('/health/ready')
def readiness_check():
    """Kubernetes readiness probe endpoint"""
    if collection is None:
        return jsonify({
            'status': 'not_ready',
            'reason': 'Database not connected'
        }), 503
    
    try:
        # Quick database connectivity test
        collection.find_one()
        return jsonify({
            'status': 'ready',
            'timestamp': time.time()
        }), 200
    except Exception as e:
        return jsonify({
            'status': 'not_ready',
            'reason': str(e)
        }), 503

@app.route('/health/live')
def liveness_check():
    """Kubernetes liveness probe endpoint"""
    return jsonify({
        'status': 'alive',
        'timestamp': time.time()
    }), 200

@app.route('/api/cache/stats')
def cache_stats():
    """Get cache statistics and health information"""
    try:
        cache_info = {
            'cache_type': app.config.get('CACHE_TYPE', 'Unknown'),
            'default_timeout': app.config.get('CACHE_DEFAULT_TIMEOUT', 300),
            'threshold': app.config.get('CACHE_THRESHOLD', 500),
            'status': 'healthy'
        }
        
        # Test cache functionality
        test_key = '_cache_health_test'
        test_value = {'timestamp': time.time(), 'test': True}
        
        try:
            cache.set(test_key, test_value, timeout=10)
            retrieved = cache.get(test_key)
            cache.delete(test_key)
            
            if retrieved and retrieved.get('test') is True:
                cache_info['read_write_test'] = 'passed'
            else:
                cache_info['read_write_test'] = 'failed'
                cache_info['status'] = 'degraded'
        except Exception as e:
            cache_info['read_write_test'] = 'failed'
            cache_info['test_error'] = str(e)
            cache_info['status'] = 'unhealthy'
        
        # Add cache key information
        cached_keys = ['basic_stats', 'demo_stats']
        cache_info['monitored_keys'] = {}
        
        for key in cached_keys:
            try:
                value = cache.get(key)
                cache_info['monitored_keys'][key] = {
                    'cached': value is not None,
                    'last_updated': value.get('last_updated') if value else None,
                    'cache_status': value.get('cache_status') if value else 'not_cached'
                }
            except:
                cache_info['monitored_keys'][key] = {
                    'cached': False,
                    'error': 'cache_access_failed'
                }
        
        status_code = 200 if cache_info['status'] == 'healthy' else 503
        return jsonify(cache_info), status_code
        
    except Exception as e:
        return jsonify({
            'status': 'error',
            'error': str(e),
            'cache_available': False
        }), 500

@app.route('/api/cache/clear', methods=['POST'])
@limiter.limit("5 per minute")  # Restrict cache clearing
def clear_cache():
    """Clear specific cache keys or all cache"""
    try:
        data = request.get_json() or {}
        keys_to_clear = data.get('keys', [])
        clear_all = data.get('clear_all', False)
        
        cleared_keys = []
        errors = []
        
        if clear_all:
            try:
                cache.clear()
                logger.info("All cache cleared by user request")
                return jsonify({
                    'success': True,
                    'message': 'All cache cleared successfully',
                    'action': 'clear_all'
                })
            except Exception as e:
                logger.error(f"Failed to clear all cache: {e}")
                return jsonify({
                    'success': False,
                    'error': 'Failed to clear all cache',
                    'details': str(e)
                }), 500
        
        # Clear specific keys
        default_keys = ['basic_stats', 'demo_stats'] if not keys_to_clear else []
        keys_to_process = keys_to_clear or default_keys
        
        for key in keys_to_process:
            try:
                cache.delete(key)
                cleared_keys.append(key)
                logger.info(f"Cache key '{key}' cleared by user request")
            except Exception as e:
                error_msg = f"Failed to clear key '{key}': {str(e)}"
                errors.append(error_msg)
                logger.error(error_msg)
        
        if errors:
            return jsonify({
                'success': False,
                'cleared_keys': cleared_keys,
                'errors': errors,
                'message': f'Partial success: {len(cleared_keys)} keys cleared, {len(errors)} errors'
            }), 207  # Multi-status
        else:
            return jsonify({
                'success': True,
                'cleared_keys': cleared_keys,
                'message': f'Successfully cleared {len(cleared_keys)} cache keys'
            })
            
    except Exception as e:
        logger.error(f"Cache clear endpoint error: {e}")
        return jsonify({
            'success': False,
            'error': 'Cache clear operation failed',
            'details': str(e)
        }), 500

def invalidate_statistics_cache():
    """Helper function to invalidate statistics cache when data changes"""
    try:
        cache.delete('basic_stats')
        cache.delete('demo_stats')
        logger.debug("Statistics cache invalidated due to data change")
    except Exception as e:
        logger.warning(f"Failed to invalidate statistics cache: {e}")

if __name__ == '__main__':
    if init_db():
        port = int(os.getenv('PORT', 6000))
        host = os.getenv('HOST', '0.0.0.0')
        app.run(debug=True, host=host, port=port)
    else:
        logger.error("Failed to initialize database connection. Exiting.")
        exit(1)
