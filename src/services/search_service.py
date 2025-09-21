"""Atlas Search service for MongoDB operations."""
import time
from typing import List, Dict, Any, Optional, Tuple
from ..models.customer import Customer, CustomerSearchCriteria
from ..services.database import DatabaseService, DatabaseOperations
from ..utils.exceptions import SearchIndexError, DatabaseOperationError, ValidationError
from ..utils.logging import StructuredLogger, log_function_call, log_database_operation
from ..utils.validators import InputValidator

logger = StructuredLogger.get_logger(__name__)


class AtlasSearchService:
    """Service for MongoDB Atlas Search operations."""
    
    def __init__(self, db_service: DatabaseService):
        """Initialize search service."""
        self.db_service = db_service
        self.db_operations = DatabaseOperations(db_service)
        
        # Default Atlas Search configuration
        self.default_search_config = {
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
            },
            'concurrent_search': True  # Enable concurrent execution by default
        }
    
    def get_search_config(self, user_settings: dict = None) -> dict:
        """
        Get search configuration merging defaults with user settings.
        
        Args:
            user_settings: User settings dictionary (can contain 'field_scores' key)
            
        Returns:
            Merged search configuration
        """
        # Start with default configuration
        config = self.default_search_config.copy()
        
        # If user settings provided, merge them
        if user_settings:
            # Merge field_scores configuration
            if 'field_scores' in user_settings:
                user_field_scores = user_settings['field_scores']
                
                # Merge fuzzy_max_edits
                if 'fuzzy_max_edits' in user_field_scores:
                    config['fuzzy_max_edits'].update(user_field_scores['fuzzy_max_edits'])
                
                # Merge boost_weights
                if 'boost_weights' in user_field_scores:
                    config['boost_weights'].update(user_field_scores['boost_weights'])
            
            # Merge concurrent_search setting
            if 'concurrent_search' in user_settings:
                config['concurrent_search'] = user_settings['concurrent_search']
        
        return config
    
    @log_function_call()
    def find_potential_duplicates(self, search_criteria: CustomerSearchCriteria, 
                                limit: int = 10, search_score_threshold: float = 0.0, 
                                user_settings: dict = None,
                                include_explain: bool = False) -> Tuple[List[Dict[str, Any]], float, Dict[str, Any]]:
        """
        Find potential duplicate customers using Atlas Search with optional explain plan.
        
        Args:
            search_criteria: Customer search criteria
            limit: Maximum number of results
            search_score_threshold: Minimum Atlas Search score threshold
            user_settings: User settings containing field_scores configuration
            include_explain: If True, include execution plan and metadata
            
        Returns:
            Tuple of (search results, search time in seconds, execution metadata)
        """
        start_time = time.time()
        
        try:
            # Build Atlas Search pipeline
            pipeline = self._build_search_pipeline(search_criteria, limit, search_score_threshold, user_settings)
            
            logger.info(
                "Executing Atlas Search for duplicate detection",
                search_fields=len(search_criteria.get_search_fields()),
                limit=limit,
                score_threshold=search_score_threshold
            )
            
            # Execute search with optional explain plan
            if include_explain:
                search_result = self.db_operations.atlas_search_with_explain(
                    pipeline=pipeline,
                    collection_name=None,
                    timeout_ms=10000,
                    include_explain=True,
                    include_metadata=True
                )
                results = search_result['results']
                execution_metadata = {
                    'execution_stats': search_result.get('execution_stats', {}),
                    'search_metadata': search_result.get('search_metadata', {}),
                    'explain_plan': search_result.get('explain_plan'),
                    'search_pipeline': pipeline
                }
            else:
                # Even when explain is not needed, we still need execution stats for the UI
                search_result = self.db_operations.atlas_search_with_explain(
                    pipeline=pipeline,
                    collection_name=None,
                    timeout_ms=10000,
                    include_explain=False,
                    include_metadata=True
                )
                results = search_result['results']
                execution_metadata = {
                    'execution_stats': search_result.get('execution_stats', {}),
                    'search_metadata': search_result.get('search_metadata', {}),
                    'explain_plan': None,  # No explain plan when not requested
                    'search_pipeline': pipeline
                }
            
            search_time = time.time() - start_time
            
            logger.info(
                "Atlas Search completed",
                results_count=len(results),
                search_time_seconds=round(search_time, 3),
                performance_category="fast" if search_time < 0.1 else "acceptable" if search_time < 0.5 else "slow",
                execution_plan_included=include_explain
            )
            
            return results, search_time, execution_metadata
            
        except Exception as e:
            search_time = time.time() - start_time
            logger.error(
                "Atlas Search query failed",
                error_message=str(e),
                search_criteria=search_criteria.to_dict(),
                search_time_before_error=search_time,
                exc_info=True
            )
            
            # Return empty results with error metadata
            empty_execution_metadata = {
                'execution_stats': {'error': str(e)},
                'search_metadata': {},
                'explain_plan': None,
                'search_pipeline': None
            }
            
            # Provide specific error handling
            if "index not found" in str(e).lower() or "unknown index" in str(e).lower():
                raise SearchIndexError(
                    "MongoDB Atlas Search index not found. Please create the search index.",
                    error_code="INDEX_NOT_FOUND",
                    details={
                        'suggested_action': 'Create search index using search_index_definition.json',
                        'db_name': self.db_service.config.DB_NAME,
                        'collection_name': self.db_service.config.COLLECTION_NAME
                    }
                )
            elif "timeout" in str(e).lower():
                raise DatabaseOperationError(
                    "Database query timeout. Please check your connection.",
                    error_code="QUERY_TIMEOUT"
                )
            elif "unauthorized" in str(e).lower() or "authentication" in str(e).lower():
                raise DatabaseOperationError(
                    "Database authentication failed. Please check your credentials.",
                    error_code="AUTH_FAILED"
                )
            else:
                raise DatabaseOperationError(f"Atlas Search query failed: {e}")
    
    @log_function_call()
    def find_customers_by_criteria(self, search_criteria: CustomerSearchCriteria, 
                                 limit: int = 100) -> List[Dict[str, Any]]:
        """
        Find customers matching search criteria using regular MongoDB queries.
        
        Args:
            search_criteria: Customer search criteria
            limit: Maximum number of results
            
        Returns:
            List of matching customer documents
        """
        try:
            # Build MongoDB query for exact and partial matches
            query_conditions = []
            criteria_dict = search_criteria.to_dict()
            
            # Map API field names to database field names
            field_mapping = {
                'first_name': 'FirstName',
                'last_name': 'LastName',
                'email': 'Email',
                'phone': ['NormalisedPhone', 'NormalisedMobile'],  # Search both phone fields
                'address': 'FormattedPostalAddressDescription'
            }
            
            for field, value in criteria_dict.items():
                db_fields = field_mapping.get(field, field)
                
                if field in ['first_name', 'last_name', 'address']:
                    # Case-insensitive partial match for names and address
                    query_conditions.append({
                        db_fields: {"$regex": f".*{value}.*", "$options": "i"}
                    })
                elif field == 'email':
                    # Case-insensitive exact match for email
                    query_conditions.append({
                        db_fields: {"$regex": f"^{value}$", "$options": "i"}
                    })
                elif field == 'phone':
                    # Handle phone field which maps to multiple database fields
                    if isinstance(db_fields, list):
                        # Search both phone fields using $or
                        phone_conditions = []
                        for db_field in db_fields:
                            phone_conditions.append({db_field: {"$regex": f".*{value}.*", "$options": "i"}})
                        query_conditions.append({"$or": phone_conditions})
                    else:
                        # Fallback for single field
                        query_conditions.append({db_fields: {"$regex": f".*{value}.*", "$options": "i"}})
            
            # Combine conditions with OR logic
            if len(query_conditions) == 1:
                query = query_conditions[0]
            else:
                query = {"$or": query_conditions}
            
            # Execute query
            results = self.db_operations.find_documents(
                filter_query=query,
                limit=limit,
                sort=[('record_type', 1), ('LastName', 1), ('FirstName', 1)]
            )
            
            # Add match indicators
            self._add_match_indicators(results, criteria_dict, field_mapping)
            
            # Sort by relevance (number of matched fields)
            results.sort(key=lambda x: len(x.get('matched_fields', [])), reverse=True)
            
            return results
            
        except Exception as e:
            logger.error("Customer search failed", error=str(e))
            raise DatabaseOperationError(f"Customer search failed: {e}")
    
    @log_database_operation("test_search_index")
    def test_search_index(self) -> Tuple[bool, str]:
        """
        Test Atlas Search index availability by running a simple search.
        
        Returns:
            Tuple of (success, message)
        """
        try:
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
                            ]
                        }
                    }
                },
                {"$limit": 1}
            ]
            
            # Try to run the search pipeline
            results = self.db_operations.aggregate(test_pipeline)
            return True, "Atlas Search index is working correctly"
            
        except Exception as e:
            error_msg = str(e).lower()
            if "index not found" in error_msg or "unknown index" in error_msg:
                return False, "Atlas Search index not found. Please create the search index using search_index_definition.json"
            else:
                return False, f"Atlas Search test failed: {str(e)}"
    
    def _build_search_pipeline(self, search_criteria: CustomerSearchCriteria, 
                             limit: int, search_score_threshold: float, user_settings: dict = None) -> List[Dict[str, Any]]:
        """Build MongoDB Atlas Search aggregation pipeline."""
        should_conditions = []
        criteria_dict = search_criteria.to_dict()
        
        # Get current search configuration (defaults + user overrides)
        search_config = self.get_search_config(user_settings)
        
        # Map API field names to database field names and their config keys
        field_mapping = {
            'first_name': 'FirstName',
            'last_name': 'LastName',
            'email': 'Email',
            'phone': {  # Phone field maps to multiple database fields with separate configs
                'NormalisedPhone': 'normalised_phone',
                'NormalisedMobile': 'normalised_mobile'
            },
            'address': 'FormattedPostalAddressDescription'
        }
        
        # Build search conditions for each provided field
        for field, value in criteria_dict.items():
            if not value:
                continue
                
            db_fields = field_mapping.get(field, field)
            
            # Validate the search value
            if field == 'email':
                try:
                    InputValidator.validate_email(value)
                except ValidationError as e:
                    logger.warning(f"Invalid email in search criteria: {e}")
                    continue
            elif field in ['first_name', 'last_name']:
                try:
                    InputValidator.validate_name(value, field)
                except ValidationError as e:
                    logger.warning(f"Invalid {field} in search criteria: {e}")
                    continue
            elif field == 'phone':
                try:
                    InputValidator.validate_phone(value)
                except ValidationError as e:
                    logger.warning(f"Invalid phone in search criteria: {e}")
                    continue
            
            # Handle phone field which maps to multiple database fields with separate configs
            if isinstance(db_fields, dict):
                # Create search conditions for each phone field using their specific config
                for db_field, config_key in db_fields.items():
                    condition = {
                        "text": {
                            "query": value,
                            "path": db_field,
                            "fuzzy": {"maxEdits": search_config['fuzzy_max_edits'].get(config_key, 1)},
                            "score": {"boost": {"value": search_config['boost_weights'].get(config_key, 1)}}
                        }
                    }
                    should_conditions.append(condition)
                continue
            
            # Build text search condition for single fields
            condition = {
                "text": {
                    "query": value,
                    "path": db_fields,
                    "fuzzy": {"maxEdits": search_config['fuzzy_max_edits'].get(field, 1)},
                    "score": {"boost": {"value": search_config['boost_weights'].get(field, 1)}}
                }
            }
            should_conditions.append(condition)
        
        if not should_conditions:
            raise ValidationError("No valid search conditions could be built")
        
        # Determine optimal minimumShouldMatch based on number of conditions
        minimum_should_match = self._calculate_minimum_should_match(should_conditions)
        
        # Build the search compound query
        search_compound = {
            "should": should_conditions
        }
        
        # Add minimumShouldMatch for better performance and precision
        if minimum_should_match > 1:
            search_compound["minimumShouldMatch"] = minimum_should_match
        
        # Get concurrent setting from user preferences (defaults to True)
        use_concurrent = search_config.get('concurrent_search', True) if search_config else True
        
        # Build the complete aggregation pipeline
        pipeline = [
            {
                "$search": {
                    "compound": search_compound,
                    "concurrent": use_concurrent  # Enable/disable parallel execution based on user setting
                }
            },
            {
                "$addFields": {
                    "search_score": {"$meta": "searchScore"}
                }
            },
            {
                "$match": {
                    "search_score": {"$gte": search_score_threshold}
                }
            },
            {"$limit": min(limit * 2, 50)},  # Over-fetch for better filtering, but cap at 50
            {"$sort": {"search_score": -1}}  # Sort by Atlas Search relevance
        ]
        
        return pipeline
    
    def _calculate_minimum_should_match(self, should_conditions: List[Dict[str, Any]]) -> int:
        """
        Calculate optimal minimumShouldMatch value based on number of search conditions.
        
        Args:
            should_conditions: List of Atlas Search should conditions
            
        Returns:
            Optimal minimumShouldMatch value for better performance and precision
        """
        num_conditions = len(should_conditions)
        
        if num_conditions <= 1:
            return 1  # Default: at least 1 condition must match
        elif num_conditions == 2:
            return 1  # Allow flexibility with 2 conditions
        elif num_conditions == 3:
            return 2  # Require 2 out of 3 matches for good precision
        elif num_conditions >= 4:
            return max(2, num_conditions // 2)  # Require at least half to match
        
        return 1  # Fallback
    
    def _add_match_indicators(self, results: List[Dict[str, Any]], 
                            search_criteria: Dict[str, Any], 
                            field_mapping: Dict[str, str]) -> None:
        """Add match indicators to show which fields matched."""
        for result in results:
            result['matched_fields'] = []
            
            for api_field, value in search_criteria.items():
                db_field = field_mapping.get(api_field, api_field)
                
                if db_field in result and result[db_field]:
                    if api_field in ['first_name', 'last_name', 'address']:
                        if value.lower() in result[db_field].lower():
                            result['matched_fields'].append(db_field)
                    elif api_field == 'email':
                        if value.lower() == result[db_field].lower():
                            result['matched_fields'].append(db_field)
                    elif api_field == 'phone':
                        if value == result[db_field]:
                            result['matched_fields'].append(db_field)
    
    @log_function_call()
    def get_statistics(self) -> Dict[str, Any]:
        """Get collection statistics."""
        try:
            # Use estimated count for total (much faster)
            total_records = self.db_operations.estimated_document_count()
            
            # Use count with fallback for filtered queries (with timeout protection)
            original_records = self.db_operations.count_documents_with_fallback(
                filter_query={"record_type": "original"}, timeout_seconds=10
            )
            duplicate_records = self.db_operations.count_documents_with_fallback(
                filter_query={"record_type": "duplicate"}, timeout_seconds=10
            )
            
            # Calculate duplicate percentage
            duplicate_percentage = (duplicate_records / total_records * 100) if total_records > 0 else 0
            
            return {
                'total_records': total_records,
                'original_records': original_records,
                'duplicate_records': duplicate_records,
                'duplicate_percentage': round(duplicate_percentage, 1),
                'data_quality_score': round(100 - duplicate_percentage, 1)
            }
        except Exception as e:
            logger.error("Failed to get statistics", error=str(e))
            return {
                'total_records': 0,
                'original_records': 0,
                'duplicate_records': 0,
                'duplicate_percentage': 0,
                'data_quality_score': 100
            }
