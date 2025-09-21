"""Core duplicate detection service with concurrent processing."""
import time
import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Any, Optional
from ..models.customer import Customer, CustomerSearchCriteria, DuplicateCandidate, DuplicateResult
from ..services.database import DatabaseService
from ..services.search_service import AtlasSearchService
from ..services.similarity_scoring import SimilarityService
from ..services.cache_service import CacheService, cached
from ..utils.exceptions import DuplicateDetectionError, ValidationError
from ..utils.logging import StructuredLogger, log_function_call
from ..utils.validators import InputValidator

logger = StructuredLogger.get_logger(__name__)


class DuplicateDetectionService:
    """Main service for detecting duplicate customer records."""
    
    def __init__(self, db_service: DatabaseService, config: Dict[str, Any] = None):
        """Initialize duplicate detection service."""
        self.db_service = db_service
        self.search_service = AtlasSearchService(db_service)
        self.similarity_service = SimilarityService()
        self._cache_service = CacheService()  # Add cache service
        
        # Concurrency configuration
        self._max_concurrent_workers = config.get('max_concurrent_workers', 4) if config else 4
        self._similarity_batch_size = config.get('similarity_batch_size', 10) if config else 10
        self._enable_concurrent_processing = config.get('enable_concurrent_processing', True) if config else True
        
        # Default settings
        self.default_settings = {
            'similarity_threshold': 0,
            'search_score_threshold': 0.0,
            'high_confidence_threshold': 70,
            'medium_confidence_threshold': 40,
            'max_results': 10,
            'demo_mode': False
        }
        
        # Override with provided config
        if config:
            self.default_settings.update(config)
    
    @log_function_call()
    def find_duplicates(self, search_criteria: CustomerSearchCriteria, 
                       settings: Dict[str, Any] = None,
                       exclude_customer_id: Optional[str] = None,
                       include_explain: bool = False) -> DuplicateResult:
        """
        Find potential duplicate customer records.
        
        Args:
            search_criteria: Customer search criteria
            settings: Detection settings (thresholds, limits, etc.)
            exclude_customer_id: Customer ID to exclude from results (prevent self-matches)
            include_explain: If True, include execution plan and metadata in results
            
        Returns:
            DuplicateResult with found duplicates and metadata
        """
        overall_start = time.time()
        
        # Merge settings with defaults
        effective_settings = self.default_settings.copy()
        if settings:
            effective_settings.update(settings)
        
        logger.info(
            "Starting duplicate detection",
            search_fields=len(search_criteria.get_search_fields()),
            similarity_threshold=effective_settings['similarity_threshold'],
            demo_mode=effective_settings.get('demo_mode', False)
        )
        
        try:
            # Execute Atlas Search to find potential matches
            search_results, search_time, execution_metadata = self.search_service.find_potential_duplicates(
                search_criteria=search_criteria,
                limit=effective_settings['max_results'] * 2,  # Over-fetch for better filtering
                search_score_threshold=effective_settings['search_score_threshold'],
                user_settings=effective_settings,
                include_explain=include_explain
            )
            
            # Process and score results
            scoring_start = time.time()
            
            # Filter out self-matches first
            filtered_results = []
            for result in search_results:
                if exclude_customer_id and str(result.get('_id')) == str(exclude_customer_id):
                    logger.debug(f"Skipping self-match for customer ID: {exclude_customer_id}")
                    continue
                filtered_results.append(result)
            
            # Choose processing method based on configuration and result size
            if self._enable_concurrent_processing and len(filtered_results) > self._similarity_batch_size:
                # Use concurrent processing for large result sets
                duplicate_candidates = self._process_candidates_concurrently(
                    filtered_results,
                    search_criteria,
                    effective_settings,
                    include_explain
                )
                logger.info(f"Used concurrent processing for {len(filtered_results)} results")
            else:
                # Use sequential processing for small result sets or when disabled
                duplicate_candidates = self._process_candidates_sequentially(
                    filtered_results,
                    search_criteria,
                    effective_settings,
                    include_explain
                )
                logger.info(f"Used sequential processing for {len(filtered_results)} results")
            
            scoring_time = time.time() - scoring_start
            
            # Sort by similarity score (best matches first)
            duplicate_candidates.sort(key=lambda x: x.similarity_score, reverse=True)
            
            # Apply final limit
            final_duplicates = duplicate_candidates[:effective_settings['max_results']]
            
            # Calculate total processing time
            total_time = time.time() - overall_start
            
            # Build performance metrics
            performance_metrics = {
                'search_time': search_time,
                'scoring_time': scoring_time,
                'total_time': total_time,
                'candidates_examined': len(search_results),
                'candidates_returned': len(final_duplicates),
                'records_per_second': int(len(search_results) / search_time) if search_time > 0 else 'Instant'
            }
            
            # Generate demo info if requested
            demo_info = {}
            if effective_settings.get('demo_mode', False):
                demo_info = self._generate_demo_info(
                    search_criteria, final_duplicates, search_time, len(search_results), effective_settings
                )
            
            logger.info(
                "Duplicate detection completed",
                duplicates_found=len(final_duplicates),
                total_time_seconds=round(total_time, 3),
                candidates_examined=len(search_results)
            )
            
            return DuplicateResult(
                search_criteria=search_criteria,
                duplicates=final_duplicates,
                total_candidates_examined=len(search_results),
                search_time_seconds=search_time,  # Fixed: Use pure Atlas Search time, not total time
                performance_metrics=performance_metrics,
                demo_info=demo_info,
                execution_stats=execution_metadata.get('execution_stats', {}),
                search_metadata=execution_metadata.get('search_metadata', {}),
                explain_plan=execution_metadata.get('explain_plan'),
                search_pipeline=execution_metadata.get('search_pipeline')
            )
            
        except Exception as e:
            total_time = time.time() - overall_start
            logger.error(
                "Duplicate detection failed",
                error=str(e),
                search_criteria=search_criteria.to_dict(),
                total_time_seconds=total_time,
                exc_info=True
            )
            
            return DuplicateResult(
                search_criteria=search_criteria,
                duplicates=[],
                total_candidates_examined=0,
                search_time_seconds=0,  # No valid search time in error case
                error=str(e),
                execution_stats={'error': str(e), 'total_time_ms': round(total_time * 1000, 2)},
                search_metadata={},
                explain_plan=None,
                search_pipeline=None
            )
    
    @log_function_call()
    def find_customers(self, search_criteria: CustomerSearchCriteria, 
                      limit: int = 100) -> List[Customer]:
        """
        Find customers matching search criteria (non-duplicate search).
        
        Args:
            search_criteria: Customer search criteria
            limit: Maximum number of results
            
        Returns:
            List of matching Customer objects
        """
        try:
            results = self.search_service.find_customers_by_criteria(search_criteria, limit)
            customers = []
            
            for result in results:
                customer = self._convert_db_record_to_customer(result)
                customers.append(customer)
            
            return customers
            
        except Exception as e:
            logger.error("Customer search failed", error=str(e))
            raise DuplicateDetectionError(f"Customer search failed: {e}")
    
    @log_function_call()
    def get_customer_by_id(self, customer_id: str) -> Optional[Customer]:
        """
        Get customer by ID.
        
        Args:
            customer_id: Customer ID
            
        Returns:
            Customer object or None if not found
        """
        try:
            object_id = InputValidator.validate_object_id(customer_id)
            if not object_id:
                raise ValidationError("Invalid customer ID format")
            
            with self.db_service.get_collection_context() as collection:
                result = collection.find_one({'_id': object_id})
                
                if result:
                    return self._convert_db_record_to_customer(result)
                
                return None
                
        except Exception as e:
            logger.error("Failed to get customer by ID", customer_id=customer_id, error=str(e))
            raise DuplicateDetectionError(f"Failed to get customer: {e}")
    
    def test_system_health(self) -> Dict[str, Any]:
        """Test system health and connectivity."""
        health_status = {
            'database': {'status': 'unknown'},
            'atlas_search': {'status': 'unknown'},
            'overall_status': 'unknown'
        }
        
        try:
            # Test database connection
            db_success, db_message = self.db_service.test_connection()
            health_status['database'] = {
                'status': 'healthy' if db_success else 'unhealthy',
                'message': db_message
            }
            
            # Test Atlas Search
            search_success, search_message = self.search_service.test_search_index()
            health_status['atlas_search'] = {
                'status': 'healthy' if search_success else 'unhealthy',
                'message': search_message
            }
            
            # Overall status
            if db_success and search_success:
                health_status['overall_status'] = 'healthy'
            elif db_success:
                health_status['overall_status'] = 'degraded'
            else:
                health_status['overall_status'] = 'unhealthy'
            
        except Exception as e:
            logger.error("Health check failed", error=str(e))
            health_status['overall_status'] = 'error'
            health_status['error'] = str(e)
        
        return health_status
    
    @cached(ttl=300, key_prefix="stats")  # Cache for 5 minutes
    def get_statistics(self) -> Dict[str, Any]:
        """Get system statistics (cached for performance)."""
        try:
            return self.search_service.get_statistics()
        except Exception as e:
            logger.error("Failed to get statistics", error=str(e))
            return {}
    
    def invalidate_statistics_cache(self) -> None:
        """Invalidate cached statistics (call after data changes)."""
        self._cache_service.delete("stats")
        logger.debug("Statistics cache invalidated")
    
    def get_cache_stats(self) -> Dict[str, Any]:
        """Get cache performance statistics."""
        return self._cache_service.get_stats()
    
    def _convert_db_record_to_customer(self, db_record: Dict[str, Any]) -> Customer:
        """Convert database record to Customer model."""
        try:
            return Customer.from_dict(db_record)
        except Exception as e:
            logger.error("Failed to convert database record to Customer", error=str(e))
            raise DuplicateDetectionError(f"Failed to convert database record: {e}")
    
    def _convert_search_criteria_to_customer(self, search_criteria: CustomerSearchCriteria) -> Customer:
        """Convert search criteria to Customer model for similarity comparison."""
        criteria_dict = search_criteria.to_dict()
        return Customer(
            first_name=criteria_dict.get('first_name'),
            last_name=criteria_dict.get('last_name'),
            email=criteria_dict.get('email'),
            phone=criteria_dict.get('phone'),
            address=criteria_dict.get('address')
        )
    
    def _generate_demo_info(self, search_criteria: CustomerSearchCriteria, 
                          results: List[DuplicateCandidate],
                          search_time: float, total_candidates: int,
                          settings: Dict[str, Any]) -> Dict[str, Any]:
        """Generate demo information for enhanced UI display."""
        return {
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
                    'details': 'Searched collection with compound query and fuzzy matching',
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
                    'result': 'Results sorted by similarity score (highest first)'
                }
            ]
        }
    
    def _get_matched_fields(self, search_customer: Customer, candidate_customer: Customer) -> List[str]:
        """Determine which fields are likely matches between two customers."""
        matched_fields = []
        
        # Check first name similarity
        if (search_customer.first_name and candidate_customer.first_name and
            search_customer.first_name.lower().strip() == candidate_customer.first_name.lower().strip()):
            matched_fields.append('first_name')
        
        # Check last name similarity
        if (search_customer.last_name and candidate_customer.last_name and
            search_customer.last_name.lower().strip() == candidate_customer.last_name.lower().strip()):
            matched_fields.append('last_name')
        
        # Check email exact match
        if (search_customer.email and candidate_customer.email and
            search_customer.email.lower().strip() == candidate_customer.email.lower().strip()):
            matched_fields.append('email')
        
        # Check phone similarity (normalize basic formatting)
        if search_customer.phone and candidate_customer.phone:
            search_phone = ''.join(filter(str.isdigit, search_customer.phone))
            candidate_phone = ''.join(filter(str.isdigit, candidate_customer.phone))
            if search_phone and candidate_phone and search_phone == candidate_phone:
                matched_fields.append('phone')
        
        # Check address similarity (simple word overlap check)
        if search_customer.address and candidate_customer.address:
            search_words = set(search_customer.address.lower().split())
            candidate_words = set(candidate_customer.address.lower().split())
            if search_words & candidate_words:  # If there's any word overlap
                matched_fields.append('address')
        
            return matched_fields
    
    def _process_candidates_concurrently(self, 
                                       search_results: List[Dict[str, Any]],
                                       search_criteria: CustomerSearchCriteria,
                                       settings: Dict[str, Any],
                                       include_explain: bool = False) -> List[DuplicateCandidate]:
        """
        Process duplicate candidates with concurrent similarity scoring.
        
        Args:
            search_results: Atlas Search results to process
            search_criteria: Original search criteria
            settings: Detection settings
            include_explain: Whether to include detailed explanations
            
        Returns:
            List of processed duplicate candidates
        """
        if not search_results:
            return []
        
        # Convert search criteria to customer for comparison
        search_customer = self._convert_search_criteria_to_customer(search_criteria)
        duplicate_candidates = []
        
        # Process results in batches for optimal concurrency
        batch_size = self._similarity_batch_size
        batches = [search_results[i:i + batch_size] for i in range(0, len(search_results), batch_size)]
        
        with ThreadPoolExecutor(max_workers=self._max_concurrent_workers) as executor:
            # Submit batch processing tasks
            future_to_batch = {
                executor.submit(
                    self._process_batch,
                    batch,
                    search_customer,
                    settings,
                    include_explain
                ): batch for batch in batches
            }
            
            # Collect results as they complete
            for future in as_completed(future_to_batch):
                try:
                    batch_candidates = future.result()
                    duplicate_candidates.extend(batch_candidates)
                except Exception as e:
                    logger.error(f"Batch processing failed: {e}", exc_info=True)
                    # Continue processing other batches even if one fails
        
        # Sort by similarity score (highest first)
        duplicate_candidates.sort(key=lambda x: x.similarity_score, reverse=True)
        
        logger.info(
            f"Concurrent processing completed: {len(duplicate_candidates)} candidates processed",
            batches=len(batches),
            concurrent_workers=self._max_concurrent_workers
        )
        
        return duplicate_candidates
    
    def _process_batch(self,
                      batch_results: List[Dict[str, Any]],
                      search_customer: Customer,
                      settings: Dict[str, Any],
                      include_explain: bool) -> List[DuplicateCandidate]:
        """
        Process a batch of search results concurrently.
        
        Args:
            batch_results: Batch of Atlas Search results
            search_customer: Converted search criteria as Customer
            settings: Detection settings
            include_explain: Whether to include detailed explanations
            
        Returns:
            List of duplicate candidates from this batch
        """
        batch_candidates = []
        
        for result in batch_results:
            try:
                # Convert database document to Customer model
                candidate_customer = self._convert_db_record_to_customer(result)
                
                # Calculate similarity score
                similarity_score = self.similarity_service.calculate_similarity_score(
                    search_customer, candidate_customer
                )
                
                # Apply similarity threshold
                if similarity_score < settings['similarity_threshold']:
                    continue
                
                # Get confidence level
                confidence = self.similarity_service.get_confidence_level(
                    similarity_score,
                    settings['high_confidence_threshold'],
                    settings['medium_confidence_threshold']
                )
                
                # Determine matched fields
                matched_fields = self._get_matched_fields(search_customer, candidate_customer)
                
                # Create duplicate candidate
                duplicate_candidate = DuplicateCandidate(
                    customer=candidate_customer,
                    similarity_score=similarity_score,
                    search_score=result.get('search_score', 0.0),
                    confidence_level=confidence,
                    matched_fields=matched_fields,
                    raw_document=result  # Store raw database document
                )
                
                # Add demo breakdown if requested
                if settings.get('demo_mode', False):
                    duplicate_candidate.demo_breakdown = self.similarity_service.calculate_detailed_similarity_breakdown(
                        search_customer, candidate_customer
                    )
                
                batch_candidates.append(duplicate_candidate)
                
            except Exception as e:
                logger.error(f"Failed to process candidate: {e}", result_id=result.get('_id'), exc_info=True)
                # Continue processing other candidates in the batch
        
        return batch_candidates
    
    def _process_candidates_sequentially(self,
                                       search_results: List[Dict[str, Any]],
                                       search_criteria: CustomerSearchCriteria,
                                       settings: Dict[str, Any],
                                       include_explain: bool = False) -> List[DuplicateCandidate]:
        """
        Process duplicate candidates sequentially (original method).
        
        Args:
            search_results: Atlas Search results to process
            search_criteria: Original search criteria
            settings: Detection settings
            include_explain: Whether to include detailed explanations
            
        Returns:
            List of processed duplicate candidates
        """
        search_customer = self._convert_search_criteria_to_customer(search_criteria)
        duplicate_candidates = []
        
        for result in search_results:
            try:
                # Convert database document to Customer model
                candidate_customer = self._convert_db_record_to_customer(result)
                
                # Calculate similarity score
                similarity_score = self.similarity_service.calculate_similarity_score(
                    search_customer, candidate_customer
                )
                
                # Apply similarity threshold
                if similarity_score < settings['similarity_threshold']:
                    continue
                
                # Get confidence level
                confidence = self.similarity_service.get_confidence_level(
                    similarity_score,
                    settings['high_confidence_threshold'],
                    settings['medium_confidence_threshold']
                )
                
                # Determine matched fields
                matched_fields = self._get_matched_fields(search_customer, candidate_customer)
                
                # Create duplicate candidate
                duplicate_candidate = DuplicateCandidate(
                    customer=candidate_customer,
                    similarity_score=similarity_score,
                    search_score=result.get('search_score', 0.0),
                    confidence_level=confidence,
                    matched_fields=matched_fields,
                    raw_document=result  # Store raw database document
                )
                
                # Add demo breakdown if requested
                if settings.get('demo_mode', False):
                    duplicate_candidate.demo_breakdown = self.similarity_service.calculate_detailed_similarity_breakdown(
                        search_customer, candidate_customer
                    )
                
                duplicate_candidates.append(duplicate_candidate)
                
            except Exception as e:
                logger.error(f"Failed to process candidate: {e}", result_id=result.get('_id'), exc_info=True)
                # Continue processing other candidates
        
        return duplicate_candidates
