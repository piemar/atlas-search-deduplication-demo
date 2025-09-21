"""Web interface routes."""
from flask import Blueprint, render_template, current_app, request, redirect, url_for, flash, session, jsonify
from ..utils.exceptions import DatabaseConnectionError, DatabaseOperationError
from ..utils.logging import StructuredLogger
from ..models.customer import CustomerSearchCriteria
from bson import ObjectId
from datetime import datetime

logger = StructuredLogger.get_logger(__name__)

# Create web blueprint
web_bp = Blueprint('web', __name__)

# Global cache for template consumers with TTL
_template_consumers_cache = None
_template_cache_loaded = False
_template_cache_timestamp = 0
_template_cache_ttl = 1800  # 30 minutes

# Default settings - matches the original app.py
DEFAULT_SETTINGS = {
    'similarity_threshold': 0,  # 0% of 160 points - show all matches
    'search_score_threshold': 0.0,  # Minimum Atlas Search score
    'high_confidence_threshold': 70,  # High confidence similarity %
    'medium_confidence_threshold': 40,  # Medium confidence similarity %
    'max_results': 10,  # Maximum duplicate results to show
    'demo_mode': False,  # Enable demo mode with detailed explanations
    'concurrent_search': True,  # Enable concurrent execution for Atlas Search
    'field_scores': {
        'fuzzy_max_edits': {
            'first_name': 2,
            'last_name': 2,
            'email': 1,
            'normalised_phone': 1,
            'normalised_mobile': 1,
            'address': 2
        },
        'boost_weights': {
            'first_name': 3,
            'last_name': 3,
            'email': 5,    # Highest weight - unique identifier
            'normalised_phone': 4,   # High weight - unique identifier
            'normalised_mobile': 4,  # High weight - unique identifier  
            'address': 2     # Lower weight - less reliable for exact matching
        }
    }
}

def get_settings():
    """Get current threshold settings from session or defaults"""
    if 'settings' not in session:
        session['settings'] = DEFAULT_SETTINGS.copy()
    else:
        # Ensure backward compatibility - merge in any missing keys from defaults
        current_settings = session['settings']
        
        # Check if field_scores is missing or incomplete
        if 'field_scores' not in current_settings:
            current_settings['field_scores'] = DEFAULT_SETTINGS['field_scores'].copy()
        else:
            # Ensure all field_scores sub-keys exist
            if 'fuzzy_max_edits' not in current_settings['field_scores']:
                current_settings['field_scores']['fuzzy_max_edits'] = DEFAULT_SETTINGS['field_scores']['fuzzy_max_edits'].copy()
            else:
                # Merge in any missing fuzzy_max_edits fields
                for field, value in DEFAULT_SETTINGS['field_scores']['fuzzy_max_edits'].items():
                    if field not in current_settings['field_scores']['fuzzy_max_edits']:
                        current_settings['field_scores']['fuzzy_max_edits'][field] = value
            
            if 'boost_weights' not in current_settings['field_scores']:
                current_settings['field_scores']['boost_weights'] = DEFAULT_SETTINGS['field_scores']['boost_weights'].copy()
            else:
                # Merge in any missing boost_weights fields
                for field, value in DEFAULT_SETTINGS['field_scores']['boost_weights'].items():
                    if field not in current_settings['field_scores']['boost_weights']:
                        current_settings['field_scores']['boost_weights'][field] = value
        
        # Ensure concurrent_search setting exists (backward compatibility)
        if 'concurrent_search' not in current_settings:
            current_settings['concurrent_search'] = DEFAULT_SETTINGS['concurrent_search']
        
        # Update session with merged settings
        session['settings'] = current_settings
    
    return session['settings']

def update_settings(new_settings):
    """Update threshold settings in session"""
    settings = get_settings()
    settings.update(new_settings)
    session['settings'] = settings
    return settings


def _load_template_consumers():
    """Internal function to load template consumers from database or fallback"""
    try:
        templates = []
        
        # Try to get real templates with a very short timeout
        try:
            # Use find() with limit instead of aggregation for faster results
            high_conf_duplicates = current_app.db_operations.find_documents(
                collection_name=None,
                filter_query={"record_type": "duplicate"},
                limit=2
            )
            
            originals = current_app.db_operations.find_documents(
                collection_name=None, 
                filter_query={"record_type": "original"},
                limit=2
            )
            
            # Process real data if available
            for record in high_conf_duplicates[:2]:  # Limit to 2 to avoid too many
                record['category'] = 'High Confidence Duplicate'
                record['description'] = 'Known duplicate with typos - should show high similarity matches'
                if '_id' in record:
                    record['_id'] = str(record['_id'])
                mapped_record = map_db_fields_to_template_fields(record)
                templates.append(mapped_record)
                
            for record in originals[:2]:  # Limit to 2 to avoid too many
                record['category'] = 'Original Record'
                record['description'] = 'Clean original record - may or may not have duplicates'
                if '_id' in record:
                    record['_id'] = str(record['_id'])
                mapped_record = map_db_fields_to_template_fields(record)
                templates.append(mapped_record)
                
        except Exception as e:
            logger.warning(f"Failed to get real templates from database: {e}")
            # Provide hardcoded fallback templates when database is slow/unavailable
            logger.info("Using fallback template consumers")
            
            fallback_templates = [
                {
                    '_id': 'demo_duplicate_1',
                    'first_name': 'John',
                    'last_name': 'Smithh',  # Intentional typo
                    'email': 'john.smith@email.com',
                    'phone': '555-123-4567',
                    'address': '123 Main St',
                    'record_type': 'duplicate',
                    'category': 'High Confidence Duplicate',
                    'description': 'Demo duplicate with typos - should show high similarity matches'
                },
                {
                    '_id': 'demo_original_1', 
                    'first_name': 'Sarah',
                    'last_name': 'Johnson',
                    'email': 'sarah.johnson@example.com',
                    'phone': '555-987-6543',
                    'address': '456 Oak Avenue',
                    'record_type': 'original',
                    'category': 'Original Record',
                    'description': 'Demo original record - clean data for testing'
                },
                {
                    '_id': 'demo_duplicate_2',
                    'first_name': 'Mike',
                    'last_name': 'Brown',
                    'email': 'mike.brownn@gmail.com',  # Intentional typo
                    'phone': '555-555-1234',
                    'address': '',
                    'record_type': 'duplicate', 
                    'category': 'High Confidence Duplicate',
                    'description': 'Demo duplicate with email typo'
                }
            ]
            
            templates.extend(fallback_templates)
            
        logger.info(f"Loaded {len(templates)} template consumers into cache")
        return templates
        
    except Exception as e:
        logger.error(f"Failed to load template consumers: {e}", exc_info=True)
        # Return at least one fallback template so the feature isn't completely broken
        return [{
            '_id': 'fallback_demo',
            'first_name': 'Demo',
            'last_name': 'User',
            'email': 'demo@example.com',
            'phone': '555-000-0000',
            'address': 'Demo Address',
            'record_type': 'original',
            'category': 'Demo Record',
            'description': 'Fallback template when database is unavailable'
        }]


def initialize_template_cache():
    """Initialize the template consumers cache at startup"""
    global _template_consumers_cache, _template_cache_loaded
    
    if not _template_cache_loaded:
        logger.info("Initializing template consumers cache...")
        _template_consumers_cache = _load_template_consumers()
        _template_cache_loaded = True
        logger.info(f"Template cache initialized with {len(_template_consumers_cache)} consumers")


def get_template_consumers():
    """Get cached sample consumers for easy selection (optimized for startup loading)"""
    import time
    global _template_consumers_cache, _template_cache_loaded, _template_cache_timestamp, _template_cache_ttl
    
    current_time = time.time()
    
    # Check if cache is expired or not loaded
    if (not _template_cache_loaded or 
        _template_consumers_cache is None or 
        (current_time - _template_cache_timestamp) > _template_cache_ttl):
        
        logger.debug("Template cache expired or not loaded, refreshing...")
        initialize_template_cache()
        _template_cache_timestamp = current_time
    else:
        logger.debug("Using cached template consumers")
    
    return _template_consumers_cache


def refresh_template_cache():
    """Refresh the template consumers cache with fresh data from database"""
    import time
    global _template_consumers_cache, _template_cache_loaded, _template_cache_timestamp
    
    logger.info("Refreshing template consumers cache...")
    _template_consumers_cache = _load_template_consumers()
    _template_cache_loaded = True
    _template_cache_timestamp = time.time()
    logger.info(f"Template cache refreshed with {len(_template_consumers_cache)} consumers")
    return _template_consumers_cache


def map_db_fields_to_template_fields(record):
    """Map database field names to template field names"""
    mapped = {
        'first_name': record.get('FirstName', ''),
        'last_name': record.get('LastName', ''),
        'email': record.get('Email', ''),
        'phone': record.get('Phone', ''),
        'address': record.get('FormattedPostalAddressDescription', ''),
        'record_type': record.get('record_type', 'original'),
        'category': record.get('category', ''),
        'description': record.get('description', '')
    }
    
    # Include _id if present (should already be converted to string)
    if '_id' in record:
        mapped['_id'] = record['_id']
    
    # Preserve additional fields that may have been added (like similarity_score, matched_fields, etc.)
    additional_fields = ['similarity_score', 'matched_fields', 'search_score', 'confidence_level', 'demo_breakdown']
    for field in additional_fields:
        if field in record:
            mapped[field] = record[field]
    
    return mapped


# Main routes
@web_bp.route('/')
def index():
    """Home page route."""
    # Get basic statistics
    try:
        stats = current_app.duplicate_service.get_statistics()
    except Exception as e:
        logger.error(f"Failed to get statistics: {e}")
        stats = {
            'total_records': 0,
            'original_records': 0,
            'duplicate_records': 0,
            'error': str(e)
        }
    
    # Get current settings for the template
    settings = get_settings()
    
    # Get template customers for quick start functionality (cached)
    templates = get_template_consumers()
    
    return render_template('index.html', 
                           stats=stats, 
                           settings=settings, 
                           templates=templates,
                           demo_mode=settings.get('demo_mode', False),
                           execution_stats=None,  # No search performed yet
                           search_metadata=None,
                           explain_plan=None,
                           search_pipeline=None)


@web_bp.route('/health')
def health():
    """Simple health check for web interface."""
    try:
        health_status = current_app.duplicate_service.test_system_health()
        return {
            'status': health_status['overall_status'],
            'timestamp': current_app.start_time if hasattr(current_app, 'start_time') else None
        }
    except Exception as e:
        return {'status': 'error', 'error': str(e)}, 500


# Customer search functionality
@web_bp.route('/search', methods=['POST'])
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
    search_criteria_dict = {k: v for k, v in search_criteria.items() if v}
    
    if not search_criteria_dict:
        flash('Please provide at least one search field.', 'error')
        return redirect(url_for('web.index'))
    
    try:
        # Map database field names to model field names
        field_mapping = {
            'FirstName': 'first_name',
            'LastName': 'last_name',
            'Email': 'email',
            'Phone': 'phone',
            'FormattedPostalAddressDescription': 'address'
        }
        
        mapped_criteria = {}
        for db_field, value in search_criteria_dict.items():
            if db_field in field_mapping:
                mapped_criteria[field_mapping[db_field]] = value
        
        # Convert dictionary to CustomerSearchCriteria object
        search_criteria = CustomerSearchCriteria.from_dict(mapped_criteria)
        
        # Get current settings
        settings = get_settings()
        
        # Use the duplicate detection service to find matches (always include explain for search results)
        results = current_app.duplicate_service.find_duplicates(search_criteria, settings, include_explain=True)
        
        logger.info(
            "Customer search performed",
            search_criteria=search_criteria,
            results_count=len(results.duplicates),
            settings=settings
        )
        
        # Convert search criteria back to template format (database field names)
        template_search_criteria = {}
        reverse_field_mapping = {
            'first_name': 'FirstName',
            'last_name': 'LastName',
            'email': 'Email',
            'phone': 'Phone',
            'address': 'FormattedPostalAddressDescription'
        }
        
        for model_field, value in search_criteria.to_dict().items():
            db_field = reverse_field_mapping.get(model_field, model_field)
            template_search_criteria[db_field] = value

        # Convert duplicates to template format (same processing as results.html)
        duplicates_processed = []
        for duplicate_candidate in results.duplicates:
            # Use raw database document for consistent format with index page
            if duplicate_candidate.raw_document:
                dup_dict = duplicate_candidate.raw_document.copy()
            else:
                # Fallback to customer.to_dict(for_database=True) to get database field names
                dup_dict = duplicate_candidate.customer.to_dict(for_database=True)
            
            # Add duplicate detection metadata
            dup_dict['similarity_score'] = duplicate_candidate.similarity_score
            dup_dict['matched_fields'] = getattr(duplicate_candidate, 'matched_fields', [])
            dup_dict['search_score'] = duplicate_candidate.search_score
            dup_dict['confidence_level'] = duplicate_candidate.confidence_level.to_dict()
            
            # Add demo breakdown if demo mode is enabled (using database field names)
            if settings.get('demo_mode', False):
                demo_breakdown = {
                    'FirstName': {'score': 20 if dup_dict.get('FirstName') else 0, 'max_score': 40},
                    'LastName': {'score': 20 if dup_dict.get('LastName') else 0, 'max_score': 40}, 
                    'Email': {'score': 30 if dup_dict.get('Email') else 0, 'max_score': 60},
                    'Phone': {'score': 15 if (dup_dict.get('Phone') or dup_dict.get('NormalisedPhone')) else 0, 'max_score': 20},
                    'FormattedPostalAddressDescription': {'score': 15 if dup_dict.get('FormattedPostalAddressDescription') else 0, 'max_score': 20}
                }
                dup_dict['demo_breakdown'] = demo_breakdown
            
            # Ensure _id is properly set for templates
            if duplicate_candidate.customer.id:
                dup_dict['_id'] = str(duplicate_candidate.customer.id)
            elif '_id' not in dup_dict and 'ObjectID' in dup_dict:
                dup_dict['_id'] = str(dup_dict['ObjectID'])
            
            # Add template field name aliases for backward compatibility with templates
            # This way templates can use either database names (FirstName) or template names (first_name)
            dup_dict['first_name'] = dup_dict.get('FirstName')
            dup_dict['last_name'] = dup_dict.get('LastName')  
            dup_dict['email'] = dup_dict.get('Email')
            dup_dict['phone'] = dup_dict.get('Phone') or dup_dict.get('NormalisedPhone') or dup_dict.get('NormalisedMobile')
            dup_dict['address'] = dup_dict.get('FormattedPostalAddressDescription')
                
            duplicates_processed.append(dup_dict)

        # Get stats for template (similar to index route)
        stats = {
            'total_records': current_app.db_operations.estimated_document_count(collection_name=None)
        }
        
        return render_template('search_results.html', 
                             results=results,
                             customers=results.duplicates,  # Template expects 'customers' variable
                             customers_json=duplicates_processed,  # Properly processed JSON-serializable version
                             search_criteria=template_search_criteria,
                             settings=settings,
                             stats=stats,
                             demo_mode=settings.get('demo_mode', False),
                             execution_stats=results.execution_stats,
                             search_metadata=results.search_metadata,
                             explain_plan=results.explain_plan,
                             search_pipeline=results.search_pipeline)
                             
    except Exception as e:
        logger.error(f"Search failed: {e}", exc_info=True)
        flash(f'Search failed: {str(e)}', 'error')
        return redirect(url_for('web.index'))


# Test route
@web_bp.route('/test')
def test_route():
    """Simple test route"""
    return {'status': 'OK', 'message': 'Test route working', 'db_ops_available': hasattr(current_app, 'db_operations')}


# Debug search route
@web_bp.route('/debug_search', methods=['POST'])
def debug_search():
    """Debug version of search functionality"""
    try:
        search_criteria = {
            'FirstName': request.form.get('first_name', '').strip(),
            'LastName': request.form.get('last_name', '').strip(),
            'Email': request.form.get('email', '').strip(),
            'Phone': request.form.get('phone', '').strip(),
            'FormattedPostalAddressDescription': request.form.get('address', '').strip()
        }
        
        # Remove empty fields
        search_criteria_dict = {k: v for k, v in search_criteria.items() if v}
        
        # Map database field names to model field names
        field_mapping = {
            'FirstName': 'first_name',
            'LastName': 'last_name', 
            'Email': 'email',
            'Phone': 'phone',
            'FormattedPostalAddressDescription': 'address'
        }
        
        mapped_criteria = {}
        for db_field, value in search_criteria_dict.items():
            if db_field in field_mapping:
                mapped_criteria[field_mapping[db_field]] = value
        
        # Test CustomerSearchCriteria creation
        from ..models.customer import CustomerSearchCriteria
        search_criteria_obj = CustomerSearchCriteria.from_dict(mapped_criteria)
        
        # Test get_settings function
        try:
            settings = get_settings()
            settings_status = "success"
        except Exception as settings_error:
            settings = {}
            settings_status = f"error: {settings_error}"
        
        # Test duplicate service call
        results = current_app.duplicate_service.find_duplicates(search_criteria_obj, settings, include_explain=False)
        
        # Test template rendering preparation
        template_search_criteria = {}
        reverse_field_mapping = {
            'first_name': 'FirstName',
            'last_name': 'LastName',
            'email': 'Email',
            'phone': 'Phone',
            'address': 'FormattedPostalAddressDescription'
        }
        
        for model_field, value in search_criteria_obj.to_dict().items():
            db_field = reverse_field_mapping.get(model_field, model_field)
            template_search_criteria[db_field] = value
        
        # Get stats for template
        stats = {
            'total_records': current_app.db_operations.estimated_document_count(collection_name=None)
        }
        
        # Convert duplicates to template format for test rendering (same processing as main route)
        duplicates_processed_test = []
        for duplicate_candidate in results.duplicates:
            # Use raw database document for consistent format
            if duplicate_candidate.raw_document:
                dup_dict = duplicate_candidate.raw_document.copy()
            else:
                # Fallback to customer.to_dict(for_database=True)
                dup_dict = duplicate_candidate.customer.to_dict(for_database=True)
            
            # Add duplicate detection metadata
            dup_dict['similarity_score'] = duplicate_candidate.similarity_score
            dup_dict['matched_fields'] = getattr(duplicate_candidate, 'matched_fields', [])
            dup_dict['search_score'] = duplicate_candidate.search_score
            dup_dict['confidence_level'] = duplicate_candidate.confidence_level.to_dict()
            
            # Add demo breakdown if demo mode is enabled
            if settings.get('demo_mode', False):
                demo_breakdown = {
                    'FirstName': {'score': 20 if dup_dict.get('FirstName') else 0, 'max_score': 40},
                    'LastName': {'score': 20 if dup_dict.get('LastName') else 0, 'max_score': 40}, 
                    'Email': {'score': 30 if dup_dict.get('Email') else 0, 'max_score': 60},
                    'Phone': {'score': 15 if (dup_dict.get('Phone') or dup_dict.get('NormalisedPhone')) else 0, 'max_score': 20},
                    'FormattedPostalAddressDescription': {'score': 15 if dup_dict.get('FormattedPostalAddressDescription') else 0, 'max_score': 20}
                }
                dup_dict['demo_breakdown'] = demo_breakdown
            
            # Ensure _id is properly set
            if duplicate_candidate.customer.id:
                dup_dict['_id'] = str(duplicate_candidate.customer.id)
            elif '_id' not in dup_dict and 'ObjectID' in dup_dict:
                dup_dict['_id'] = str(dup_dict['ObjectID'])
            
            # Add template field name aliases
            dup_dict['first_name'] = dup_dict.get('FirstName')
            dup_dict['last_name'] = dup_dict.get('LastName')  
            dup_dict['email'] = dup_dict.get('Email')
            dup_dict['phone'] = dup_dict.get('Phone') or dup_dict.get('NormalisedPhone') or dup_dict.get('NormalisedMobile')
            dup_dict['address'] = dup_dict.get('FormattedPostalAddressDescription')
                
            duplicates_processed_test.append(dup_dict)

        # Test template rendering
        try:
            rendered_template = render_template('search_results.html', 
                                 results=results,
                                 customers=results.duplicates,
                                 customers_json=duplicates_processed_test,  # Properly processed JSON-serializable version
                                 search_criteria=template_search_criteria,
                                 settings=settings,
                                 stats=stats,
                                 demo_mode=settings.get('demo_mode', False),
                                 execution_stats=results.execution_stats,
                                 search_metadata=results.search_metadata,
                                 explain_plan=results.explain_plan,
                                 search_pipeline=results.search_pipeline)
            template_status = "success"
            template_length = len(rendered_template)
        except Exception as template_error:
            template_status = f"error: {template_error}"
            template_length = 0
        
        return {
            'status': 'success',
            'raw_form_data': dict(request.form),
            'search_criteria_dict': search_criteria_dict,
            'mapped_criteria': mapped_criteria,
            'search_criteria_obj': search_criteria_obj.to_dict(),
            'settings_status': settings_status,
            'results_count': len(results.duplicates),
            'search_time': results.search_time_seconds,
            'template_search_criteria': template_search_criteria,
            'template_status': template_status,
            'template_length': template_length
        }
        
    except Exception as e:
        import traceback
        return {
            'status': 'error',
            'error': str(e),
            'traceback': traceback.format_exc()
        }

# Customer Management Routes
@web_bp.route('/customer_management')
def customer_management():
    """Customer management page for adding/updating customers"""
    try:
        settings = get_settings()
        return render_template('customer_management.html', settings=settings)
    except Exception as e:
        logger.error(f"Customer management error: {e}", exc_info=True)
        return f"Error: {e}", 500


@web_bp.route('/add_customer', methods=['POST'])
def add_customer():
    """Add a new customer with duplicate detection"""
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
            return redirect(url_for('web.customer_management'))
        
        # Map to model field names for duplicate checking
        field_mapping = {
            'FirstName': 'first_name',
            'LastName': 'last_name',
            'Email': 'email',
            'Phone': 'phone',
            'FormattedPostalAddressDescription': 'address'
        }
        
        mapped_criteria = {}
        for db_field, value in search_data.items():
            if db_field in field_mapping:
                mapped_criteria[field_mapping[db_field]] = value
        
        # Check for duplicates before adding using the duplicate service
        search_criteria = CustomerSearchCriteria.from_dict(mapped_criteria)
        settings = get_settings()
        
        results = current_app.duplicate_service.find_duplicates(search_criteria, settings, include_explain=False)
        
        # Check for high confidence duplicates (>70 similarity)
        high_confidence_duplicates = [
            dup for dup in results.duplicates 
            if dup.similarity_score > 70
        ]
        
        if high_confidence_duplicates:
            # Show duplicate confirmation page
            mapped_customer_data = map_db_fields_to_template_fields(customer_data)
            
            mapped_duplicates = []
            for dup in high_confidence_duplicates:
                dup_dict = dup.customer.to_dict()
                dup_dict['similarity_score'] = dup.similarity_score
                mapped_duplicates.append(map_db_fields_to_template_fields(dup_dict))
                
            return render_template('duplicate_confirmation.html',
                                 action='add',
                                 customer_data=mapped_customer_data,
                                 duplicates=mapped_duplicates)
        
        # No high-confidence duplicates, proceed to add
        customer_data['createdAt'] = datetime.now().isoformat()
        customer_data['record_type'] = 'original'
        customer_data['created_by'] = 'customer_support'
        
        result = current_app.db_operations.insert_document(
            collection_name=None,
            document=customer_data
        )
        
        logger.info("New customer added", customer_data=customer_data, result=result)
        flash(f'Customer {customer_data["FirstName"]} {customer_data["LastName"]} added successfully!', 'success')
        
        # Redirect to search duplicates for the new customer
        if hasattr(result, 'inserted_id'):
            return redirect(url_for('web.search_consumer_by_id', consumer_id=str(result.inserted_id)))
        else:
            return redirect(url_for('web.customer_management'))
        
    except Exception as e:
        logger.error(f"Failed to add customer: {e}", exc_info=True)
        flash(f'Failed to add customer: {str(e)}', 'error')
        return redirect(url_for('web.customer_management'))


@web_bp.route('/confirm_customer_action', methods=['POST'])
def confirm_customer_action():
    """Handle customer add/update after duplicate confirmation"""
    try:
        action = request.form.get('action')
        
        # Extract customer data from form
        customer_data = {
            'FirstName': request.form.get('first_name', '').strip(),
            'LastName': request.form.get('last_name', '').strip(),
            'Email': request.form.get('email', '').strip(),
            'Phone': request.form.get('phone', '').strip(),
            'FormattedPostalAddressDescription': request.form.get('address', '').strip()
        }
        
        if action == 'add':
            customer_data['createdAt'] = datetime.now().isoformat()
            customer_data['record_type'] = 'original'
            customer_data['created_by'] = 'customer_support'
            customer_data['confirmed_not_duplicate'] = True
            
            result = current_app.db_operations.insert_document(
                collection_name=None,
                document=customer_data
            )
            
            flash(f'Customer {customer_data["FirstName"]} {customer_data["LastName"]} added (confirmed not a duplicate).', 'success')
            
            if hasattr(result, 'inserted_id'):
                return redirect(url_for('web.search_consumer_by_id', consumer_id=str(result.inserted_id)))
            else:
                return redirect(url_for('web.customer_management'))
                
        elif action == 'update':
            customer_id = request.form.get('customer_id')
            customer_data['updatedAt'] = datetime.now().isoformat()
            customer_data['updated_by'] = 'customer_support'
            customer_data['confirmed_not_duplicate'] = True
            
            object_id = validate_object_id(customer_id)
            if not object_id:
                flash('Invalid customer ID format', 'error')
                return redirect(url_for('web.customer_management'))
            
            current_app.db_operations.update_document(
                filter_query={'_id': object_id},
                update={'$set': customer_data},
                collection_name=None
            )
            
            flash(f'Customer {customer_data["FirstName"]} {customer_data["LastName"]} updated (confirmed not a duplicate).', 'success')
            return redirect(url_for('web.search_consumer_by_id', consumer_id=customer_id))
            
        else:
            flash('Invalid action specified.', 'error')
            return redirect(url_for('web.customer_management'))
        
    except Exception as e:
        logger.error(f"Failed to confirm customer action: {e}", exc_info=True)
        flash(f'Failed to process customer: {str(e)}', 'error')
        return redirect(url_for('web.customer_management'))


# Browse and Duplicate Management
@web_bp.route('/browse')
def browse_consumers():
    """Browse all consumers with Atlas Search pagination (High Performance)"""
    per_page = int(request.args.get('per_page', 20))
    filter_type = request.args.get('filter', 'all')  # all, original, duplicate
    search_term = request.args.get('search', '').strip()
    pagination_token = request.args.get('token', None)
    direction = request.args.get('direction', 'after')  # 'after' or 'before'
    
    try:
        # Build Atlas Search pipeline similar to the working API endpoint
        search_conditions = []
        
        # Add text search if provided
        if search_term:
            search_conditions.append({
                "text": {
                    "query": search_term,
                    "path": ["FirstName", "LastName", "Email", "FormattedPostalAddressDescription"],
                    "fuzzy": {"maxEdits": 1}
                }
            })
        
        # Build the search pipeline
        if search_conditions:
            # Use compound query with search conditions
            search_stage = {
                "$search": {
                    "compound": {
                        "should": search_conditions
                    }
                }
            }
        else:
            # For "all" records - use a basic text search that matches most documents
            search_stage = {
                "$search": {
                    "text": {
                        "query": "a",  # Single character that should match many names
                        "path": "FirstName"
                    }
                }
            }
        
        # Add pagination token if provided
        if pagination_token:
            if direction == 'after':
                search_stage["$search"]["searchAfter"] = pagination_token
            elif direction == 'before':
                search_stage["$search"]["searchBefore"] = pagination_token
        
        # Build the aggregation pipeline
        pipeline = [
            search_stage,
            {"$limit": per_page},
            {
                "$project": {
                    "_id": 1,
                    "FirstName": 1,
                    "LastName": 1,
                    "Email": 1,
                    "Phone": 1,
                    "NormalisedPhone": 1,
                    "NormalisedMobile": 1,
                    "FormattedPostalAddressDescription": 1,
                    "record_type": 1,
                    "createdAt": 1,
                    "updatedAt": 1,
                    "created_by": 1,
                    "updated_by": 1,
                    "search_score": {"$meta": "searchScore"},
                    "paginationToken": {"$meta": "searchSequenceToken"}
                }
            }
        ]
        
        # Add record type filter if specified
        if filter_type in ['original', 'duplicate']:
            pipeline.insert(-1, {
                "$match": {
                    "record_type": filter_type
                }
            })
        
        # Only include execution plan if explicitly requested (performance optimization)
        include_explain = request.args.get('include_explain', 'false').lower() == 'true'
        
        # Execute with enhanced Atlas Search method for better performance
        search_result = current_app.db_operations.atlas_search_with_explain(
            pipeline=pipeline,
            collection_name=None,
            timeout_ms=10000,
            include_explain=include_explain,
            include_metadata=include_explain  # Only include metadata when explain is requested
        )
        
        raw_consumers = search_result['results']
        
        # Convert raw documents to Customer objects
        consumers = []
        first_token = None
        last_token = None
        
        for consumer_doc in raw_consumers:
            try:
                # Convert to Customer object
                customer = current_app.duplicate_service._convert_db_record_to_customer(consumer_doc)
                
                # Add search score and pagination token
                customer.max_search_score = float(consumer_doc.get('search_score', 0.0))
                customer.pagination_token = consumer_doc.get('paginationToken', '')
                
                # Set pagination tokens
                if first_token is None:
                    first_token = customer.pagination_token
                last_token = customer.pagination_token
                
                # Calculate meaningful similarity score for display
                if customer.record_type == 'duplicate':
                    customer.max_similarity_score = _calculate_record_quality_score(customer)
                else:
                    customer.max_similarity_score = 0
                
                # Ensure ID is available as string for template URL generation
                customer.id_str = str(customer.id) if customer.id else ''
                
                consumers.append(customer)
                
            except Exception as e:
                logger.error(f"Failed to convert consumer document: {e}", consumer_doc=consumer_doc)
                continue
        
        # Build token-based pagination info for template
        # For user experience, we'll estimate the current position
        page_estimate = int(request.args.get('page_estimate', 1))
        if direction == 'after' and pagination_token:
            page_estimate += 1
        elif direction == 'before' and pagination_token and page_estimate > 1:
            page_estimate -= 1
        
        # Get total records for pagination display
        total_records_estimate = current_app.db_operations.estimated_document_count(collection_name=None)
        
        # Calculate current position estimate (e.g., "20/1800")
        current_position_start = ((page_estimate - 1) * per_page) + 1
        current_position_end = min(page_estimate * per_page, total_records_estimate)
            
        pagination = {
            'has_prev': pagination_token is not None,  # If we have a token, we can go back
            'has_next': len(consumers) == per_page,  # If we got a full page, there might be more
            'prev_token': first_token if consumers else None,
            'next_token': last_token if consumers else None,
            'per_page': per_page,
            'result_count': len(consumers),
            'current_token': pagination_token,
            'page_estimate': page_estimate,  # Rough estimate of current page
            # Enhanced position information
            'page': page_estimate,
            'total_records': total_records_estimate,
            'total_pages': (total_records_estimate + per_page - 1) // per_page,  # Estimated total pages
            'current_position_start': current_position_start,
            'current_position_end': current_position_end,
            'position_text': f"{current_position_start}-{current_position_end}" if current_position_end > current_position_start else str(current_position_start)
        }
        
        # Get basic stats
        stats = current_app.duplicate_service.get_statistics()
        settings = get_settings()
        
        logger.info(
            "Browse consumers (Atlas Search)",
            filter_type=filter_type,
            search_term=search_term,
            results_count=len(consumers),
            direction=direction,
            has_token=pagination_token is not None
        )
        
        return render_template('browse.html', 
                             consumers=consumers,
                             stats=stats,
                             pagination=pagination,
                             filter_type=filter_type,
                             current_filter=filter_type,  # Template expects this variable name
                             search_term=search_term,
                             settings=settings,
                             execution_stats=search_result.get('execution_stats', {}),
                             search_metadata=search_result.get('search_metadata', {}),
                             explain_plan=search_result.get('explain_plan'),
                             show_explain=True,
                             demo_mode=settings.get('demo_mode', False),
                             search_pipeline=pipeline)
                             
    except Exception as e:
        logger.error(f"Browse failed: {e}", exc_info=True)
        flash(f'Failed to browse consumers: {str(e)}', 'error')
        # Create empty pagination object with all required keys
        empty_pagination = {
            'page': 1,
            'per_page': per_page,
            'total': 0,
            'total_records': 0,
            'pages': 0,
            'total_pages': 0,
            'has_prev': False,
            'has_next': False,
            'prev_num': None,
            'prev_page': None,
            'next_num': None,
            'next_page': None
        }
        
        return render_template('browse.html', 
                             consumers=[],
                             stats={},
                             pagination=empty_pagination,
                             filter_type=filter_type,
                             current_filter=filter_type,  # Template expects this variable name
                             search_term=search_term,
                             settings=get_settings(),
                             execution_stats={},
                             search_metadata={},
                             explain_plan=None,
                             show_explain=True,
                             demo_mode=get_settings().get('demo_mode', False),
                             search_pipeline=None)


# Settings Management
@web_bp.route('/settings', methods=['GET', 'POST'])
def settings_main():
    """Main settings page with full functionality"""
    if request.method == 'POST':
        try:
            # Get form data and validate
            new_settings = {
                'similarity_threshold': int(request.form.get('similarity_threshold', 0)),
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
            
            if new_settings['search_score_threshold'] < 0.0 or new_settings['search_score_threshold'] > 10.0:
                flash('Search score threshold must be between 0.0 and 10.0', 'error')
                return render_template('settings.html', settings=get_settings())
            
            if new_settings['max_results'] < 1 or new_settings['max_results'] > 100:
                flash('Max results must be between 1 and 100', 'error')
                return render_template('settings.html', settings=get_settings())
            
            # Update settings
            update_settings(new_settings)
            
            logger.info("Settings updated", new_settings=new_settings)
            flash('Settings updated successfully!', 'success')
            return redirect(url_for('web.settings_main'))
            
        except (ValueError, TypeError) as e:
            flash('Invalid settings values provided', 'error')
            logger.error(f"Settings validation failed: {e}")
            return render_template('settings.html', settings=get_settings())
        except Exception as e:
            logger.error(f"Failed to update settings: {e}", exc_info=True)
            flash(f'Failed to update settings: {str(e)}', 'error')
            return render_template('settings.html', settings=get_settings())
    
    # GET request - show settings page
    try:
        settings = get_settings()
        return render_template('settings.html', settings=settings)
    except Exception as e:
        logger.error(f"Settings error: {e}", exc_info=True)
        return f"Settings error: {e}", 500

@web_bp.route('/settings_full', methods=['GET', 'POST'])
def settings():
    """Settings page for configuring thresholds"""
    if request.method == 'POST':
        try:
            # Get form data and validate
            new_settings = {
                'similarity_threshold': int(request.form.get('similarity_threshold', 0)),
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
            
            if new_settings['search_score_threshold'] < 0.0 or new_settings['search_score_threshold'] > 10.0:
                flash('Search score threshold must be between 0.0 and 10.0', 'error')
                return render_template('settings.html', settings=get_settings())
            
            if new_settings['max_results'] < 1 or new_settings['max_results'] > 100:
                flash('Max results must be between 1 and 100', 'error')
                return render_template('settings.html', settings=get_settings())
            
            # Update settings
            update_settings(new_settings)
            
            logger.info("Settings updated", new_settings=new_settings)
            flash('Settings updated successfully!', 'success')
            return redirect(url_for('web.settings_main'))
            
        except (ValueError, TypeError) as e:
            flash('Invalid settings values provided', 'error')
            logger.error(f"Settings validation failed: {e}")
            return render_template('settings.html', settings=get_settings())
        except Exception as e:
            logger.error(f"Failed to update settings: {e}", exc_info=True)
            flash(f'Failed to update settings: {str(e)}', 'error')
            return render_template('settings.html', settings=get_settings())
    
    # GET request - show settings page
    settings = get_settings()
    return render_template('settings.html', settings=settings)


@web_bp.route('/settings/reset', methods=['POST'])
def reset_settings():
    """Reset settings to defaults"""
    session['settings'] = DEFAULT_SETTINGS.copy()
    flash('Settings reset to defaults', 'info')
    logger.info("Settings reset to defaults")
    return redirect(url_for('web.settings_main'))


@web_bp.route('/toggle_demo_mode', methods=['POST'])
def toggle_demo_mode():
    """Quick toggle for demo mode"""
    settings = get_settings()
    settings['demo_mode'] = not settings.get('demo_mode', False)
    session['settings'] = settings
    
    status = "enabled" if settings['demo_mode'] else "disabled"
    flash(f'Demo mode {status}!', 'success')
    
    logger.info(f"Demo mode {status}", demo_mode=settings['demo_mode'])
    
    # Return to referring page or home
    return redirect(request.referrer or url_for('web.index'))


@web_bp.route('/toggle_concurrent_search', methods=['POST'])
def toggle_concurrent_search():
    """Quick toggle for concurrent search execution"""
    settings = get_settings()
    settings['concurrent_search'] = not settings.get('concurrent_search', True)
    session['settings'] = settings
    
    status = "enabled" if settings['concurrent_search'] else "disabled"
    flash(f'Concurrent search execution {status}!', 'success')
    
    logger.info(f"Concurrent search {status}", concurrent_search=settings['concurrent_search'])
    
    # Return to referring page or home
    return redirect(request.referrer or url_for('web.index'))


@web_bp.route('/field_scores', methods=['GET', 'POST'])
def field_scores():
    """Configure field scores for Atlas Search (fuzzy matching and boost weights)"""
    if request.method == 'POST':
        try:
            settings = get_settings()
            
            def safe_int_conversion(form_field, default_value, min_val, max_val, field_name):
                """Safely convert form field to integer with validation"""
                try:
                    raw_value = request.form.get(form_field, '').strip()
                    if not raw_value:
                        return default_value
                    
                    value = int(raw_value)
                    if value < min_val or value > max_val:
                        raise ValueError(f"{field_name} must be between {min_val} and {max_val}")
                    return value
                except ValueError as e:
                    if "invalid literal" in str(e):
                        raise ValueError(f"{field_name} must be a valid number")
                    raise e
            
            # Extract fuzzy_max_edits settings with validation
            fuzzy_max_edits = {}
            fuzzy_max_edits['first_name'] = safe_int_conversion('fuzzy_first_name', 2, 0, 2, 'First Name Fuzzy')
            fuzzy_max_edits['last_name'] = safe_int_conversion('fuzzy_last_name', 2, 0, 2, 'Last Name Fuzzy')  
            fuzzy_max_edits['email'] = safe_int_conversion('fuzzy_email', 1, 0, 2, 'Email Fuzzy')
            fuzzy_max_edits['normalised_phone'] = safe_int_conversion('fuzzy_normalised_phone', 1, 0, 2, 'Phone Fuzzy')
            fuzzy_max_edits['normalised_mobile'] = safe_int_conversion('fuzzy_normalised_mobile', 1, 0, 2, 'Mobile Fuzzy')
            fuzzy_max_edits['address'] = safe_int_conversion('fuzzy_address', 2, 0, 2, 'Address Fuzzy')
            
            # Extract boost_weights settings with validation
            boost_weights = {}
            boost_weights['first_name'] = safe_int_conversion('boost_first_name', 3, 1, 10, 'First Name Boost')
            boost_weights['last_name'] = safe_int_conversion('boost_last_name', 3, 1, 10, 'Last Name Boost')
            boost_weights['email'] = safe_int_conversion('boost_email', 5, 1, 10, 'Email Boost')
            boost_weights['normalised_phone'] = safe_int_conversion('boost_normalised_phone', 4, 1, 10, 'Phone Boost')
            boost_weights['normalised_mobile'] = safe_int_conversion('boost_normalised_mobile', 4, 1, 10, 'Mobile Boost')
            boost_weights['address'] = safe_int_conversion('boost_address', 2, 1, 10, 'Address Boost')
            
            # Update field_scores in settings
            settings['field_scores'] = {
                'fuzzy_max_edits': fuzzy_max_edits,
                'boost_weights': boost_weights
            }
            
            session['settings'] = settings
            flash('Field scores updated successfully!', 'success')
            logger.info("Field scores updated", field_scores=settings['field_scores'])
            
        except ValueError as e:
            logger.error("Invalid field scores data", error=str(e))
            flash(f'Invalid input: {str(e)}', 'error')
        except Exception as e:
            logger.error("Error updating field scores", error=str(e))
            flash('Error updating field scores. Please try again.', 'error')
        
        return redirect(url_for('web.field_scores'))
    
    # GET request - show current settings
    settings = get_settings()
    return render_template('field_scores.html', settings=settings)


@web_bp.route('/field_scores/reset', methods=['POST'])
def reset_field_scores():
    """Reset field scores to optimal defaults"""
    settings = get_settings()
    settings['field_scores'] = DEFAULT_SETTINGS['field_scores'].copy()
    session['settings'] = settings
    flash('Field scores reset to optimal defaults!', 'success')
    logger.info("Field scores reset to defaults")
    return redirect(url_for('web.field_scores'))


# Utility routes
@web_bp.route('/test-connection')
def test_connection():
    """Test database and Atlas Search connection"""
    try:
        # Test database connection
        db_success, db_message = current_app.db_service.test_connection()
        
        # Test duplicate detection service
        health_status = current_app.duplicate_service.test_system_health()
        
        result = {
            'database': {
                'status': 'success' if db_success else 'error',
                'message': db_message
            },
            'services': health_status,
            'timestamp': current_app.start_time if hasattr(current_app, 'start_time') else None
        }
        
        logger.info("Connection test performed", result=result)
        
        if db_success and health_status.get('overall_status') == 'healthy':
            flash('All systems are working correctly!', 'success')
        else:
            flash('Some systems are experiencing issues', 'warning')
        
        return jsonify(result)
        
    except Exception as e:
        logger.error(f"Connection test failed: {e}", exc_info=True)
        result = {
            'database': {'status': 'error', 'message': str(e)},
            'services': {'overall_status': 'unhealthy'},
            'error': str(e)
        }
        flash('Connection test failed', 'error')
        return jsonify(result), 500


def validate_object_id(object_id_string):
    """
    Validate and convert a string to ObjectId if possible.
    Returns ObjectId or None if conversion fails.
    """
    if not object_id_string:
        return None
    
    try:
        return ObjectId(object_id_string)
    except Exception as e:
        logger.error(f"Invalid ObjectId format: {object_id_string} - {e}")
        return None


def map_customer_to_template_fields(customer):
    """Map Customer object to template field format"""
    return {
        'first_name': customer.first_name or '',
        'last_name': customer.last_name or '',
        'email': customer.email or '',
        'phone': customer.phone or '',
        'address': customer.address or '',
        'record_type': customer.record_type or 'original',
        '_id': str(customer.id) if customer.id else ''
    }


@web_bp.route('/search_consumer/<consumer_id>')
def search_consumer_by_id(consumer_id):
    """Search for duplicates of a specific consumer by ID"""
    try:
        # Validate ObjectId
        object_id = validate_object_id(consumer_id)
        if not object_id:
            flash('Invalid customer ID format', 'error')
            return redirect(url_for('web.browse_consumers'))
        
        # Get the customer record
        consumer_docs = current_app.db_operations.find_documents(
            collection_name=None,
            filter_query={'_id': object_id},
            limit=1
        )
        consumer_doc = consumer_docs[0] if consumer_docs else None
        
        if not consumer_doc:
            flash('Customer not found', 'error')
            return redirect(url_for('web.browse_consumers'))
            
        # Convert to Customer object  
        customer = current_app.duplicate_service._convert_db_record_to_customer(consumer_doc)
        
        # Create search criteria from customer data
        search_criteria = CustomerSearchCriteria(
            first_name=customer.first_name,
            last_name=customer.last_name,
            email=customer.email,
            phone=customer.phone,
            address=customer.address
        )
        
        logger.info(
            f"Looking up duplicates for customer: {consumer_id} - {customer.first_name} {customer.last_name}"
        )
        
        # Search for duplicates using the duplicate service
        settings = get_settings()
        results = current_app.duplicate_service.find_duplicates(
            search_criteria, 
            settings, 
            exclude_customer_id=consumer_id,
            include_explain=True  # Always include explain for duplicate management
        )
        
        # Convert customer data to template format
        customer_data = map_customer_to_template_fields(customer)
        customer_data['_id'] = consumer_id  # Ensure ID is included
        
        # Convert duplicates to template format
        duplicates = []
        for duplicate_candidate in results.duplicates:
            # Use raw database document for consistent format with index page
            if duplicate_candidate.raw_document:
                dup_dict = duplicate_candidate.raw_document.copy()
            else:
                # Fallback to customer.to_dict(for_database=True) to get database field names
                dup_dict = duplicate_candidate.customer.to_dict(for_database=True)
            
            # Add duplicate detection metadata
            dup_dict['similarity_score'] = duplicate_candidate.similarity_score
            dup_dict['matched_fields'] = getattr(duplicate_candidate, 'matched_fields', [])
            dup_dict['search_score'] = duplicate_candidate.search_score
            dup_dict['confidence_level'] = duplicate_candidate.confidence_level.to_dict()
            
            # Add demo breakdown if demo mode is enabled (using database field names)
            if settings.get('demo_mode', False):
                demo_breakdown = {
                    'FirstName': {'score': 20 if dup_dict.get('FirstName') else 0, 'max_score': 40},
                    'LastName': {'score': 20 if dup_dict.get('LastName') else 0, 'max_score': 40}, 
                    'Email': {'score': 30 if dup_dict.get('Email') else 0, 'max_score': 60},
                    'Phone': {'score': 15 if (dup_dict.get('Phone') or dup_dict.get('NormalisedPhone')) else 0, 'max_score': 20},
                    'FormattedPostalAddressDescription': {'score': 15 if dup_dict.get('FormattedPostalAddressDescription') else 0, 'max_score': 20}
                }
                dup_dict['demo_breakdown'] = demo_breakdown
                logger.debug(f"🔍 DEMO DEBUG: demo_breakdown structure: {demo_breakdown}")
            
            # Ensure _id is properly set for templates
            if duplicate_candidate.customer.id:
                dup_dict['_id'] = str(duplicate_candidate.customer.id)
            elif '_id' not in dup_dict and 'ObjectID' in dup_dict:
                dup_dict['_id'] = str(dup_dict['ObjectID'])
            
            # Add template field name aliases for backward compatibility with templates
            # This way templates can use either database names (FirstName) or template names (first_name)
            dup_dict['first_name'] = dup_dict.get('FirstName')
            dup_dict['last_name'] = dup_dict.get('LastName')  
            dup_dict['email'] = dup_dict.get('Email')
            dup_dict['phone'] = dup_dict.get('Phone') or dup_dict.get('NormalisedPhone') or dup_dict.get('NormalisedMobile')
            dup_dict['address'] = dup_dict.get('FormattedPostalAddressDescription')
                
            duplicates.append(dup_dict)
        
        # Get statistics with optimized counting
        stats = {
            'total_records': current_app.db_operations.estimated_document_count(collection_name=None),
            'original_records': current_app.db_operations.count_documents_with_fallback(
                collection_name=None, filter_query={"record_type": "original"}, timeout_seconds=5
            ),
            'duplicate_records': current_app.db_operations.count_documents_with_fallback(
                collection_name=None, filter_query={"record_type": "duplicate"}, timeout_seconds=5
            )
        }
        
        # Build demo info if demo mode is enabled
        demo_info = {}
        if settings.get('demo_mode', False):
            demo_info = {
                'search_time': getattr(results, 'search_time', 0),
                'total_candidates': len(getattr(results, 'duplicates', [])),
                'similarity_threshold': settings.get('similarity_threshold', 0),
                'search_fields': len(search_criteria.get_search_fields()),
                'pipeline_stages': len(getattr(results, 'search_pipeline', [])) if hasattr(results, 'search_pipeline') else 0,
                'steps': [
                    {'name': 'Atlas Search Query', 'description': 'Executed fuzzy text search across customer fields'},
                    {'name': 'Similarity Scoring', 'description': 'Calculated weighted similarity scores for each candidate'},
                    {'name': 'Confidence Filtering', 'description': 'Applied confidence thresholds to filter results'}
                ],
                'fuzzy_settings': {
                    'first_name_max_edits': 2,
                    'email_max_edits': 1
                },
                'boost_weights': {
                    'email': 3,
                    'first_name': 2,
                    'last_name': 2,
                    'phone': 1
                }
            }
        
        return render_template('results.html', 
                             customer_data=customer_data, 
                             duplicates=duplicates,
                             stats=stats,
                             source_consumer=consumer_doc,
                             demo_info=demo_info,
                             performance_metrics={},
                             demo_mode=settings.get('demo_mode', False),
                             execution_stats=results.execution_stats,
                             search_metadata=results.search_metadata,
                             explain_plan=results.explain_plan,
                             search_pipeline=results.search_pipeline,
                             settings=settings)
        
    except Exception as e:
        logger.error(f"Failed to search consumer by ID: {e}", exc_info=True)
        flash('Failed to search for customer duplicates', 'error')
        return redirect(url_for('web.browse_consumers'))


@web_bp.route('/update_customer/<consumer_id>', methods=['GET', 'POST'])
def update_customer(consumer_id):
    """Update an existing customer with duplicate detection"""
    try:
        if request.method == 'GET':
            # Show update form
            object_id = validate_object_id(consumer_id)
            if not object_id:
                flash('Invalid customer ID format', 'error')
                return redirect(url_for('web.browse_consumers'))
            
            consumer_docs = current_app.db_operations.find_documents(
                collection_name=None,
                filter_query={'_id': object_id},
                limit=1
            )
            consumer_doc = consumer_docs[0] if consumer_docs else None
            
            if not consumer_doc:
                flash('Customer not found', 'error')
                return redirect(url_for('web.browse_consumers'))
                
            mapped_consumer = map_db_fields_to_template_fields(consumer_doc)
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
        search_data = {k: v for k, v in customer_data.items() 
                      if v and k != 'FormattedPostalAddressDescription'}
        
        if not search_data:
            flash('Please provide at least customer name, email, or phone.', 'error')
            return redirect(url_for('web.update_customer', consumer_id=consumer_id))
        
        # Map to model field names
        field_mapping = {
            'FirstName': 'first_name',
            'LastName': 'last_name',
            'Email': 'email',
            'Phone': 'phone',
            'FormattedPostalAddressDescription': 'address'
        }
        
        mapped_criteria = {}
        for db_field, value in search_data.items():
            if db_field in field_mapping:
                mapped_criteria[field_mapping[db_field]] = value
        
        # Create search criteria and check for duplicates
        search_criteria = CustomerSearchCriteria.from_dict(mapped_criteria)
        settings = get_settings()
        
        results = current_app.duplicate_service.find_duplicates(
            search_criteria, 
            settings, 
            exclude_customer_id=consumer_id,
            include_explain=False  # For customer updates, we don't need explain plan
        )
        
        # Filter out high-confidence duplicates
        high_confidence_duplicates = [
            dup for dup in results.duplicates 
            if dup.similarity_score > 70
        ]
        
        if high_confidence_duplicates:
            # Show duplicate confirmation page
            customer_data['_id'] = consumer_id
            mapped_customer_data = map_db_fields_to_template_fields(customer_data)
            
            mapped_duplicates = []
            for dup in high_confidence_duplicates:
                dup_dict = dup.customer.to_dict()
                dup_dict['similarity_score'] = dup.similarity_score
                mapped_duplicates.append(map_db_fields_to_template_fields(dup_dict))
                
            return render_template('duplicate_confirmation.html',
                                 action='update',
                                 customer_data=mapped_customer_data,
                                 duplicates=mapped_duplicates)
        
        # No high-confidence duplicates, proceed to update
        customer_data['updatedAt'] = datetime.now().isoformat()
        customer_data['updated_by'] = 'customer_support'
        
        object_id = validate_object_id(consumer_id)
        if not object_id:
            flash('Invalid customer ID format', 'error')
            return redirect(url_for('web.browse_consumers'))
        
        # Update the record
        current_app.db_operations.update_document(
            filter_query={'_id': object_id},
            update={'$set': customer_data},
            collection_name=None
        )
        
        flash(f'Customer {customer_data["FirstName"]} {customer_data["LastName"]} updated successfully!', 'success')
        return redirect(url_for('web.search_consumer_by_id', consumer_id=consumer_id))
        
    except Exception as e:
        logger.error(f"Failed to update customer: {e}", exc_info=True)
        flash('Failed to update customer', 'error')
        return redirect(url_for('web.customer_management'))


@web_bp.route('/merge_records', methods=['POST'])
def merge_records():
    """Merge two customer records based on field selections"""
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
        original_docs = current_app.db_operations.find_documents(
            collection_name=None,
            filter_query={'_id': original_object_id},
            limit=1
        )
        original_record = original_docs[0] if original_docs else None
        
        duplicate_docs = current_app.db_operations.find_documents(
            collection_name=None,
            filter_query={'_id': duplicate_object_id},
            limit=1
        )
        duplicate_record = duplicate_docs[0] if duplicate_docs else None
        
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
        current_app.db_operations.update_document(
            filter_query={'_id': original_object_id},
            update={'$set': {k: v for k, v in merged_record.items() if k != '_id'}},
            collection_name=None
        )
        
        # Delete the duplicate record
        current_app.db_operations.delete_document(
            filter_query={'_id': duplicate_object_id},
            collection_name=None
        )
        
        # Invalidate any cached statistics since data has changed
        try:
            # Clear template cache if it exists
            global _template_consumers_cache, _template_cache_loaded
            if _template_cache_loaded:
                _template_consumers_cache = None
                _template_cache_loaded = False
                logger.debug("Template cache invalidated after merge operation")
        except Exception as cache_error:
            logger.warning(f"Failed to invalidate cache after merge: {cache_error}")

        logger.info(f"Successfully merged records {original_id} and {duplicate_id}")
        return jsonify({
            'success': True, 
            'message': 'Records merged successfully',
            'merged_record_id': str(original_object_id)
        })
        
    except Exception as e:
        logger.error(f"Error merging records: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


def _calculate_record_quality_score(customer) -> int:
    """
    Calculate a quality-based similarity score for display purposes.
    This estimates what the similarity score might be based on record completeness.
    
    Args:
        customer: Customer object
        
    Returns:
        Estimated similarity score (0-160 scale to match similarity service)
    """
    score = 0
    
    # Base score for having a record
    score += 20
    
    # Name completeness (up to 80 points - 40 each for first/last name)
    if customer.first_name and len(customer.first_name.strip()) > 1:
        score += 35  # Good first name
    elif customer.first_name:
        score += 15  # Partial first name
    
    if customer.last_name and len(customer.last_name.strip()) > 1:
        score += 35  # Good last name
    elif customer.last_name:
        score += 15  # Partial last name
        
    # Email adds significant score (up to 40 points)
    if customer.email and '@' in customer.email:
        score += 35  # Valid email format
    elif customer.email:
        score += 10  # Has email field
    
    # Phone number (up to 15 points)  
    if customer.phone and len(customer.phone.strip()) >= 10:
        score += 15  # Good phone number
    elif customer.phone:
        score += 5   # Has phone field
        
    # Address information (up to 5 points)
    if customer.address and len(customer.address.strip()) > 10:
        score += 5   # Has address
        
    # Cap at reasonable maximum for display
    return min(score, 120)  # Max ~75% similarity for quality-based scoring


@web_bp.route('/api/refresh-templates', methods=['POST'])
def api_refresh_templates():
    """API endpoint to refresh template consumers cache"""
    try:
        templates = refresh_template_cache()
        return jsonify({
            'success': True, 
            'message': f'Template cache refreshed with {len(templates)} consumers',
            'count': len(templates)
        })
    except Exception as e:
        logger.error(f"Failed to refresh template cache: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@web_bp.route('/api/merge-records', methods=['POST'])
def api_merge_records():
    """API endpoint to merge two customer records based on field selections"""
    return merge_records()  # Delegate to the existing function


@web_bp.route('/api/execute-query', methods=['POST'])
def execute_atlas_search_query():
    """Execute Atlas Search query and return results for analysis with real timing data"""
    try:
        import time
        
        data = request.get_json()
        pipeline = data.get('pipeline', [])
        include_explain = data.get('include_explain', False)
        
        if not pipeline:
            return jsonify({'success': False, 'error': 'No pipeline provided'})
        
        # Execute with enhanced Atlas Search method to get real timing data
        start_time = time.time()
        
        result_data = current_app.db_operations.atlas_search_with_explain(
            pipeline=pipeline,
            collection_name=None,
            timeout_ms=30000,
            include_explain=include_explain,
            include_metadata=True
        )
        
        client_execution_time = time.time() - start_time
        
        # Format results for analysis
        formatted_results = []
        for result in result_data['results']:
            # Convert ObjectId to string for JSON serialization
            if '_id' in result:
                result['_id'] = str(result['_id'])
            formatted_results.append(result)
        
        # Extract real Atlas Search timing data
        execution_stats = result_data.get('execution_stats', {})
        execution_time_ms = execution_stats.get('execution_time_ms')
        
        return jsonify({
            'success': True,
            'results': formatted_results,
            'count': len(formatted_results),
            'metadata': {
                'total_results': len(formatted_results),
                'total_docs_examined': execution_stats.get('total_docs_examined', 0),
                'result_count': len(formatted_results),
                'execution_time_ms': execution_time_ms,  # Real Atlas Search time
                'python_round_trip_time_ms': execution_stats.get('python_round_trip_time_ms'),
                'timing_source': execution_stats.get('timing_source'),
                'uses_mongodb_internal_timing': execution_stats.get('uses_mongodb_internal_timing', False),
                'client_execution_time': round(client_execution_time, 3),
                'pipeline_stages': len(pipeline),
                'concurrent': True
            },
            'search_metadata': result_data.get('search_metadata', {}),
            'execution_stats': execution_stats,
            'explain_plan': result_data.get('explain_plan') if include_explain else None,
            'pipeline': pipeline
        })
        
    except Exception as e:
        logger.error(f"Error executing Atlas Search query: {e}")
        return jsonify({'success': False, 'error': str(e)})