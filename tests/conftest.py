"""
Pytest configuration and fixtures for refactored application
"""
import pytest
import os
import sys
from unittest.mock import Mock, MagicMock, patch

# Add the parent directory to Python path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

# Set test environment variables
os.environ['MONGODB_URI'] = 'mongodb://localhost:27017/test'
os.environ['FLASK_ENV'] = 'testing'
os.environ['DB_NAME'] = 'test_db'
os.environ['COLLECTION_NAME'] = 'test_collection'
os.environ['FLASK_SECRET_KEY'] = 'test-secret-key'


@pytest.fixture(scope='session', autouse=True)
def setup_test_environment():
    """Set up test environment before all tests"""
    # Mock external dependencies to avoid issues during testing
    
    # Mock MongoDB
    mock_mongo_client = MagicMock()
    mock_collection = MagicMock()
    mock_collection.estimated_document_count.return_value = 1000
    mock_collection.count_documents.return_value = 100
    mock_collection.find.return_value = []
    mock_collection.aggregate.return_value = []
    mock_collection.find_one.return_value = None
    mock_collection.insert_one.return_value = Mock(inserted_id='test_id')
    mock_collection.update_one.return_value = Mock(modified_count=1)
    mock_collection.delete_one.return_value = Mock(deleted_count=1)
    
    mock_db = MagicMock()
    mock_db.__getitem__.return_value = mock_collection
    
    mock_mongo_client.__getitem__.return_value = mock_db
    mock_mongo_client.server_info.return_value = {'version': '7.0'}
    mock_mongo_client.admin.command.return_value = {'ok': 1}
    
    with patch('pymongo.MongoClient', return_value=mock_mongo_client):
        yield


@pytest.fixture
def mock_mongodb_collection():
    """Mock MongoDB collection for testing"""
    mock_collection = Mock()
    mock_collection.estimated_document_count.return_value = 1000
    mock_collection.count_documents.return_value = 100
    mock_collection.find.return_value = []
    mock_collection.aggregate.return_value = []
    mock_collection.find_one.return_value = None
    mock_collection.insert_one.return_value = Mock(inserted_id='test_id')
    mock_collection.update_one.return_value = Mock(modified_count=1)
    mock_collection.delete_one.return_value = Mock(deleted_count=1)
    return mock_collection


@pytest.fixture
def sample_customer_data():
    """Sample customer data for testing (new format)"""
    return {
        'first_name': 'John',
        'last_name': 'Smith',
        'email': 'john.smith@example.com',
        'phone': '555-123-4567',
        'address': '123 Main St, Anytown, ST 12345'
    }


@pytest.fixture
def sample_customer_db_format():
    """Sample customer data in database format"""
    return {
        'FirstName': 'John',
        'LastName': 'Smith',
        'Email': 'john.smith@example.com',
        'Phone': '555-123-4567',
        'FormattedPostalAddressDescription': '123 Main St, Anytown, ST 12345',
        'record_type': 'original',
        '_id': 'test_id'
    }


@pytest.fixture
def sample_duplicate_data():
    """Sample duplicate customer data for testing"""
    return {
        'first_name': 'Jon',  # Typo
        'last_name': 'Smith',
        'email': 'john.smith@example.com',  # Same email
        'phone': '555-123-4567',
        'address': '123 Main Street, Anytown, ST 12345'
    }


@pytest.fixture
def mock_database_service():
    """Mock database service for testing"""
    mock_service = Mock()
    mock_service.connect.return_value = True
    mock_service.test_connection.return_value = (True, "Test successful")
    mock_service.get_collection.return_value = Mock()
    mock_service.get_collection_context.return_value.__enter__ = Mock()
    mock_service.get_collection_context.return_value.__exit__ = Mock(return_value=None)
    return mock_service


@pytest.fixture
def mock_config():
    """Mock configuration for testing"""
    from src.config.testing import TestingConfig
    return TestingConfig()


# Configure pytest
pytest_plugins = []
