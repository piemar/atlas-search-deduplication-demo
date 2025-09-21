"""Database service with proper connection management."""
import atexit
import threading
import time
from contextlib import contextmanager
from typing import Optional, Dict, Any, List
from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError, OperationFailure
from ..config.base import Config
from ..utils.exceptions import DatabaseConnectionError, DatabaseOperationError
from ..utils.logging import StructuredLogger, log_database_operation
from bson import ObjectId
from datetime import datetime
import json
import base64

logger = StructuredLogger.get_logger(__name__)


def convert_mongodb_types_to_json(obj):
    """Convert MongoDB-specific types to JSON-serializable types."""
    if isinstance(obj, ObjectId):
        return str(obj)
    elif isinstance(obj, bytes):
        # Convert bytes to base64 string for JSON serialization
        return {
            'data': base64.b64encode(obj).decode('utf-8'),
            '_type': 'bytes'
        }
    elif hasattr(obj, 'time') and hasattr(obj, 'inc'):  # Timestamp type
        return {
            'time': obj.time,
            'inc': obj.inc,
            '_type': 'Timestamp'
        }
    elif isinstance(obj, datetime):
        return obj.isoformat()
    elif isinstance(obj, dict):
        return {key: convert_mongodb_types_to_json(value) for key, value in obj.items()}
    elif isinstance(obj, list):
        return [convert_mongodb_types_to_json(item) for item in obj]
    else:
        return obj


class DatabaseService:
    """Database service with connection pooling and health monitoring."""
    
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls, config: Config = None):
        """Singleton pattern for database service."""
        if not cls._instance:
            with cls._lock:
                if not cls._instance:
                    cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self, config: Config = None):
        """Initialize database service."""
        if hasattr(self, '_initialized'):
            return
        
        if not config:
            raise ValueError("Configuration is required")
        
        self.config = config
        self._client: Optional[MongoClient] = None
        self._db: Optional[Database] = None
        self._is_connected = False
        self._connection_lock = threading.Lock()
        self._health_check_interval = 30  # seconds
        self._last_health_check = 0
        
        # Register cleanup handler
        atexit.register(self.cleanup)
        self._initialized = True
    
    def connect(self) -> bool:
        """Establish database connection with proper error handling."""
        with self._connection_lock:
            if self._is_connected and self._client:
                return True
            
            try:
                logger.info("Establishing database connection")
                
                # Create MongoDB client with optimized connection settings
                self._client = MongoClient(
                    self.config.MONGODB_URI,
                    serverSelectionTimeoutMS=5000,
                    connectTimeoutMS=10000,
                    socketTimeoutMS=20000,
                    maxPoolSize=50,          # Production-ready pool size
                    minPoolSize=5,
                    maxIdleTimeMS=30000,
                    waitQueueTimeoutMS=5000,
                    retryWrites=True,
                    retryReads=True,
                    w='majority',
                    readPreference='primaryPreferred'
                )
                
                # Test the connection
                self._client.server_info()
                logger.info("Successfully connected to MongoDB")
                
                # Initialize database reference
                self._db = self._client[self.config.DB_NAME]
                self._is_connected = True
                
                return True
                
            except (ConnectionFailure, ServerSelectionTimeoutError) as e:
                logger.error(
                    "Failed to connect to MongoDB",
                    error=str(e),
                    mongodb_uri_masked=self._mask_uri(self.config.MONGODB_URI)
                )
                self._is_connected = False
                raise DatabaseConnectionError(f"Failed to connect to MongoDB: {e}")
            
            except Exception as e:
                logger.error("Unexpected database connection error", error=str(e))
                self._is_connected = False
                raise DatabaseConnectionError(f"Unexpected database error: {e}")
    
    def disconnect(self) -> None:
        """Disconnect from database."""
        with self._connection_lock:
            if self._client:
                try:
                    self._client.close()
                    logger.info("Database connection closed")
                except Exception as e:
                    logger.error("Error closing database connection", error=str(e))
                finally:
                    self._client = None
                    self._db = None
                    self._is_connected = False
    
    def cleanup(self) -> None:
        """Cleanup database connections on application exit."""
        logger.info("Cleaning up database connections")
        self.disconnect()
    
    def get_collection(self, collection_name: str = None) -> Collection:
        """Get database collection with health checks."""
        if not self._is_connected:
            self.connect()
        
        # Perform periodic health checks
        self._perform_health_check()
        
        if self._db is None:
            raise DatabaseConnectionError("Database not connected")
        
        collection_name = collection_name or self.config.COLLECTION_NAME
        return self._db[collection_name]
    
    def get_database(self) -> Database:
        """Get database reference."""
        if not self._is_connected:
            self.connect()
        
        if self._db is None:
            raise DatabaseConnectionError("Database not connected")
        
        return self._db
    
    @contextmanager
    def get_collection_context(self, collection_name: str = None):
        """Context manager for collection operations."""
        collection = None
        try:
            collection = self.get_collection(collection_name)
            yield collection
        except Exception as e:
            logger.error(
                "Collection operation failed",
                collection=collection_name or self.config.COLLECTION_NAME,
                error=str(e)
            )
            raise
    
    def ping(self) -> bool:
        """Ping database to check connectivity."""
        try:
            if not self._client:
                return False
            
            # Ping with timeout
            self._client.admin.command('ping')
            return True
        except Exception as e:
            logger.warning("Database ping failed", error=str(e))
            return False
    
    def get_connection_info(self) -> Dict[str, Any]:
        """Get connection information for monitoring."""
        if not self._client:
            return {
                'connected': False,
                'client': None
            }
        
        try:
            server_info = self._client.server_info()
            return {
                'connected': self._is_connected,
                'server_version': server_info.get('version'),
                'db_name': self.config.DB_NAME,
                'collection_name': self.config.COLLECTION_NAME,
                'connection_pool_size': getattr(self._client, 'max_pool_size', 'unknown')
            }
        except Exception as e:
            logger.error("Failed to get connection info", error=str(e))
            return {
                'connected': False,
                'error': str(e)
            }
    
    @log_database_operation("test_connection")
    def test_connection(self) -> tuple[bool, str]:
        """
        Test database connection and Atlas Search index availability.
        Returns tuple (success, message)
        """
        try:
            collection = self.get_collection()
            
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
                            ]
                        }
                    }
                },
                {"$limit": 1}
            ]
            
            # Try to run the search pipeline
            list(collection.aggregate(test_pipeline))
            return True, f"Database and Atlas Search working. Found {count} records."
            
        except Exception as e:
            error_msg = str(e).lower()
            logger.error("Database connection test failed", error=str(e))
            
            if "index not found" in error_msg or "unknown index" in error_msg:
                return False, "Atlas Search index not found. Please create the search index using search_index_definition.json"
            elif "timeout" in error_msg:
                return False, "Database connection timeout. Please check your MongoDB URI."
            elif "unauthorized" in error_msg or "authentication" in error_msg:
                return False, "Database authentication failed. Please check your credentials."
            else:
                return False, f"Database error: {str(e)}"
    
    def _perform_health_check(self) -> None:
        """Perform periodic health check."""
        current_time = time.time()
        if current_time - self._last_health_check > self._health_check_interval:
            if not self.ping():
                logger.warning("Database health check failed, attempting reconnection")
                self._is_connected = False
                try:
                    self.connect()
                except Exception as e:
                    logger.error("Failed to reconnect to database", error=str(e))
            else:
                logger.debug("Database health check passed")
            
            self._last_health_check = current_time
    
    @staticmethod
    def _mask_uri(uri: str) -> str:
        """Mask sensitive information in MongoDB URI for logging."""
        if not uri:
            return "***EMPTY***"
        
        # Simple masking - show only the scheme and host parts
        if '://' in uri:
            parts = uri.split('://')
            if len(parts) > 1:
                after_scheme = parts[1]
                if '@' in after_scheme:
                    # mongodb://user:pass@host/db -> mongodb://***:***@host/db
                    user_pass, host_part = after_scheme.split('@', 1)
                    return f"{parts[0]}://***:***@{host_part}"
                else:
                    return f"{parts[0]}://***"
        
        return uri[:20] + "***" if len(uri) > 20 else "***"


class DatabaseOperations:
    """Common database operations with error handling."""
    
    def __init__(self, db_service: DatabaseService):
        self.db_service = db_service
    
    @log_database_operation("count_documents")
    def count_documents(self, collection_name: str = None, filter_query: Dict[str, Any] = None) -> int:
        """Count documents with error handling."""
        try:
            with self.db_service.get_collection_context(collection_name) as collection:
                return collection.count_documents(filter_query or {})
        except Exception as e:
            logger.error("Failed to count documents", error=str(e))
            raise DatabaseOperationError(f"Count operation failed: {e}")
    
    @log_database_operation("estimated_count")
    def estimated_document_count(self, collection_name: str = None) -> int:
        """Get estimated document count (much faster, no filters supported)."""
        try:
            with self.db_service.get_collection_context(collection_name) as collection:
                return collection.estimated_document_count()
        except Exception as e:
            logger.error("Failed to get estimated count", error=str(e))
            # Fallback to regular count if estimation fails
            try:
                return collection.count_documents({})
            except Exception as fallback_error:
                logger.error("Fallback count also failed", error=str(fallback_error))
                raise DatabaseOperationError(f"Count operation failed: {e}")
    
    @log_database_operation("count_with_timeout")
    def count_documents_with_fallback(self, collection_name: str = None, filter_query: Dict[str, Any] = None, 
                                    timeout_seconds: int = 5) -> int:
        """Count documents with graceful fallback for slow operations."""
        # If no filter (counting all), use fast estimated count
        if not filter_query:
            return self.estimated_document_count(collection_name)
        
        # For filtered counts, try with shorter timeout using PyMongo's built-in timeout
        try:
            # Set a shorter timeout for this specific operation
            with self.db_service.get_collection_context(collection_name) as collection:
                # Use maxTimeMS to limit query execution time (in milliseconds)
                result = collection.count_documents(
                    filter_query, 
                    maxTimeMS=timeout_seconds * 1000  # Convert to milliseconds
                )
                return result
                
        except Exception as e:
            logger.warning(f"Count with filter timed out or failed after {timeout_seconds}s: {e}")
            # For filtered queries that fail, return 0 rather than crashing
            return 0
    
    @log_database_operation("find_documents")
    def find_documents(self, collection_name: str = None, filter_query: Dict[str, Any] = None, 
                      limit: int = None, skip: int = None, sort: List[tuple] = None) -> List[Dict[str, Any]]:
        """Find documents with error handling."""
        try:
            with self.db_service.get_collection_context(collection_name) as collection:
                cursor = collection.find(filter_query or {})
                
                if sort:
                    cursor = cursor.sort(sort)
                if skip:
                    cursor = cursor.skip(skip)
                if limit:
                    cursor = cursor.limit(limit)
                
                return list(cursor)
        except Exception as e:
            logger.error("Failed to find documents", error=str(e))
            raise DatabaseOperationError(f"Find operation failed: {e}")
    
    @log_database_operation("aggregate")
    def aggregate(self, pipeline: List[Dict[str, Any]], collection_name: str = None, timeout_ms: int = 10000) -> List[Dict[str, Any]]:
        """Execute aggregation pipeline with error handling and timeout."""
        try:
            with self.db_service.get_collection_context(collection_name) as collection:
                # Add maxTimeMS to limit aggregation execution time
                return list(collection.aggregate(pipeline, maxTimeMS=timeout_ms))
        except Exception as e:
            logger.error("Failed to execute aggregation", error=str(e), pipeline_stages=len(pipeline))
            raise DatabaseOperationError(f"Aggregation failed: {e}")
    
    @log_database_operation("atlas_search_paginated")
    def atlas_search_paginated(self, search_query: Dict[str, Any], limit: int = 20, 
                              pagination_token: str = None, direction: str = 'after',
                              collection_name: str = None, timeout_ms: int = 10000,
                              include_explain: bool = False) -> Dict[str, Any]:
        """
        Execute Atlas Search with pagination support using searchAfter/searchBefore.
        
        Args:
            search_query: Atlas Search query (compound, text, etc.)
            limit: Number of documents to return
            pagination_token: Token for pagination (from searchSequenceToken)
            direction: 'after' for next page, 'before' for previous page
            collection_name: Collection to search in
            timeout_ms: Timeout for the operation
            include_explain: If True, also returns the execution plan
            
        Returns:
            Dict containing 'documents', pagination 'tokens', and optional 'explain_plan'
        """
        try:
            # Build the base $search stage with concurrent execution
            search_stage = {
                "$search": {
                    **search_query,
                    "concurrent": True  # Enable parallel execution for better performance
                    # Note: Sort is handled by Atlas Search relevance scoring by default
                    # Custom sorting requires fields to be indexed as sortable
                }
            }
            
            # Add pagination token if provided
            if pagination_token:
                if direction == 'after':
                    search_stage["$search"]["searchAfter"] = pagination_token
                elif direction == 'before':
                    search_stage["$search"]["searchBefore"] = pagination_token
            
            # Build the aggregation pipeline with metadata collection
            pipeline = [
                search_stage,
                {"$limit": limit},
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

            # Build metadata pipeline to get execution statistics
            meta_pipeline = [
                {
                    "$searchMeta": {
                        **search_query,
                        "concurrent": True
                    }
                }
            ]
            
            # Execute the aggregation and collect metadata
            with self.db_service.get_collection_context(collection_name) as collection:
                # Get search results
                results = list(collection.aggregate(pipeline, maxTimeMS=timeout_ms))
                
                # Get search metadata (execution stats)
                try:
                    meta_results = list(collection.aggregate(meta_pipeline, maxTimeMS=timeout_ms))
                    search_metadata = meta_results[0] if meta_results else {}
                except Exception as e:
                    logger.warning(f"Failed to get search metadata: {e}")
                    search_metadata = {}
                
                # Get execution plan if requested
                explain_plan = None
                if include_explain:
                    try:
                        # Get explain plan using the explain parameter
                        explain_cursor = collection.aggregate(pipeline, explain=True, maxTimeMS=timeout_ms)
                        explain_plan = list(explain_cursor)[0] if explain_cursor else None
                    except Exception as e:
                        logger.warning(f"Failed to get explain plan: {e}")
                        try:
                            # Fallback: try with different explain method
                            explain_result = collection.database.command("explain", {
                                "aggregate": collection.name,
                                "pipeline": pipeline,
                                "cursor": {}
                            })
                            explain_plan = explain_result
                        except Exception as e2:
                            logger.warning(f"Fallback explain also failed: {e2}")
                            explain_plan = {"error": f"Explain failed: {str(e)}, Fallback: {str(e2)}"}
            
            # Extract pagination tokens
            first_token = results[0]["paginationToken"] if results else None
            last_token = results[-1]["paginationToken"] if results else None
            
            result_data = {
                'documents': results,
                'pagination': {
                    'first_token': first_token,
                    'last_token': last_token,
                    'has_results': len(results) > 0,
                    'result_count': len(results)
                },
                'search_metadata': search_metadata,
                'execution_stats': {
                    'total_docs_examined': search_metadata.get('count', {}).get('total', 0),
                    'execution_time_ms': search_metadata.get('facet', {}).get('executionTimeMillis', None)
                }
            }
            
            if include_explain:
                result_data['explain_plan'] = explain_plan
            
            return result_data
            
        except Exception as e:
            logger.error("Failed to execute Atlas Search with pagination", error=str(e))
            raise DatabaseOperationError(f"Atlas Search pagination failed: {e}")

    @log_database_operation("atlas_search_with_explain")
    def atlas_search_with_explain(self, pipeline: List[Dict[str, Any]], 
                                  collection_name: str = None, 
                                  timeout_ms: int = 10000,
                                  include_explain: bool = False,
                                  include_metadata: bool = True) -> Dict[str, Any]:
        """
        Execute Atlas Search aggregation with metadata and optional explain plan.
        
        Args:
            pipeline: Atlas Search aggregation pipeline
            collection_name: Collection to search in
            timeout_ms: Timeout for the operation
            include_explain: If True, also returns the execution plan
            include_metadata: If True, includes search metadata for performance stats
            
        Returns:
            Dict containing 'results', 'search_metadata', 'execution_stats', and optional 'explain_plan'
        """
        import time
        
        try:
            # Add concurrent execution to $search stages
            enhanced_pipeline = []
            for stage in pipeline:
                if "$search" in stage:
                    # Create a copy and add concurrent execution
                    enhanced_stage = stage.copy()
                    enhanced_stage["$search"]["concurrent"] = True
                    enhanced_pipeline.append(enhanced_stage)
                else:
                    enhanced_pipeline.append(stage)
            
            # Optimize pipeline to include search metadata using $$SEARCH_META
            if include_metadata:
                # Add a $addFields stage to capture search metadata
                enhanced_pipeline.append({
                    "$addFields": {
                        "_searchMeta": "$$SEARCH_META"
                    }
                })
            
            # Execute the aggregation and collect metadata
            with self.db_service.get_collection_context(collection_name) as collection:
                # Get search results and measure actual Atlas Search execution time
                atlas_search_time_start = time.time()
                results = list(collection.aggregate(enhanced_pipeline, maxTimeMS=timeout_ms))
                atlas_search_execution_time_ms = (time.time() - atlas_search_time_start) * 1000
                
                # Extract search metadata from results if included
                search_metadata = {}
                if include_metadata and results:
                    # Get metadata from the first result that has it
                    for result in results:
                        if '_searchMeta' in result:
                            search_metadata = result['_searchMeta']
                            # Remove the metadata from the result documents
                            result.pop('_searchMeta', None)
                            break
            
            # Try to get MongoDB's internal Atlas Search execution time first
            # If not available, fall back to Python-measured time
            execution_time_ms = atlas_search_execution_time_ms  # Default to Python timing
            total_docs_examined = 0
            
            if search_metadata:
                # Extract document count from $$SEARCH_META structure
                total_docs_examined = (
                    search_metadata.get('count', {}).get('lowerBound', 0) if isinstance(search_metadata.get('count'), dict) else 
                    search_metadata.get('count', 0) if isinstance(search_metadata.get('count'), int) else
                    search_metadata.get('total', 0) if isinstance(search_metadata.get('total'), int) else 0
                )
                
                # Try to get MongoDB's internal execution time from search metadata
                # Atlas Search may provide execution timing in various metadata fields
                mongodb_execution_time = None
                
                # Check various possible locations for internal timing
                if isinstance(search_metadata, dict):
                    # Check for facet execution time
                    if 'facet' in search_metadata and isinstance(search_metadata['facet'], dict):
                        mongodb_execution_time = search_metadata['facet'].get('executionTimeMillis')
                    
                    # Check for other timing fields that Atlas Search might provide
                    if mongodb_execution_time is None:
                        mongodb_execution_time = search_metadata.get('executionTimeMillis')
                    
                    if mongodb_execution_time is None:
                        mongodb_execution_time = search_metadata.get('execution_time_ms')
                
                # Use MongoDB's internal timing if available, otherwise use Python timing
                if mongodb_execution_time is not None and isinstance(mongodb_execution_time, (int, float)):
                    execution_time_ms = mongodb_execution_time
                    logger.debug(f"Using MongoDB internal Atlas Search time: {mongodb_execution_time}ms vs Python measured: {atlas_search_execution_time_ms:.1f}ms")
                else:
                    logger.debug(f"MongoDB internal timing not available, using Python measured time: {atlas_search_execution_time_ms:.1f}ms")
            
            result_data = {
                'results': convert_mongodb_types_to_json(results),
                'search_metadata': convert_mongodb_types_to_json(search_metadata),
                'execution_stats': {
                    'total_docs_examined': total_docs_examined,
                    'execution_time_ms': execution_time_ms,  # Pure Atlas Search time (MongoDB internal or Python fallback)
                    'python_round_trip_time_ms': round(atlas_search_execution_time_ms, 2),  # Python-measured total time
                    'result_count': len(results),
                    'has_metadata': bool(search_metadata),
                    'uses_mongodb_internal_timing': execution_time_ms != atlas_search_execution_time_ms,
                    'timing_source': 'mongodb_internal' if execution_time_ms != atlas_search_execution_time_ms else 'python_measured'
                }
            }
            
            # Note: Atlas Search doesn't support traditional explain plans
            # The search_metadata already contains execution information
            if include_explain:
                result_data['explain_plan'] = {
                    'docs_examined': total_docs_examined,
                    'execution_time_ms': execution_time_ms,
                    'python_round_trip_time_ms': round(atlas_search_execution_time_ms, 2),
                    'timing_source': 'mongodb_internal' if execution_time_ms != atlas_search_execution_time_ms else 'python_measured',
                    'note': 'Atlas Search does not support traditional MongoDB explain plans',
                    'search_metadata_available': bool(search_metadata)
                }
            
            return result_data
            
        except Exception as e:
            logger.error("Failed to execute Atlas Search with explain", error=str(e))
            raise DatabaseOperationError(f"Atlas Search with explain failed: {e}")
    
    @log_database_operation("insert_document")
    def insert_document(self, document: Dict[str, Any], collection_name: str = None) -> str:
        """Insert single document with error handling."""
        try:
            with self.db_service.get_collection_context(collection_name) as collection:
                result = collection.insert_one(document)
                return str(result.inserted_id)
        except Exception as e:
            logger.error("Failed to insert document", error=str(e))
            raise DatabaseOperationError(f"Insert operation failed: {e}")
    
    @log_database_operation("update_document")
    def update_document(self, filter_query: Dict[str, Any], update: Dict[str, Any], 
                       collection_name: str = None, upsert: bool = False) -> int:
        """Update single document with error handling."""
        try:
            with self.db_service.get_collection_context(collection_name) as collection:
                result = collection.update_one(filter_query, update, upsert=upsert)
                return result.modified_count
        except Exception as e:
            logger.error("Failed to update document", error=str(e))
            raise DatabaseOperationError(f"Update operation failed: {e}")
    
    @log_database_operation("delete_document")
    def delete_document(self, filter_query: Dict[str, Any], collection_name: str = None) -> int:
        """Delete single document with error handling."""
        try:
            with self.db_service.get_collection_context(collection_name) as collection:
                result = collection.delete_one(filter_query)
                return result.deleted_count
        except Exception as e:
            logger.error("Failed to delete document", error=str(e))
            raise DatabaseOperationError(f"Delete operation failed: {e}")
