"""
Pytest configuration and fixtures
"""
import pytest
import os
import sys
from unittest.mock import Mock

# Add the parent directory to Python path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

# Set test environment variables
os.environ['MONGODB_URI'] = 'mongodb://localhost:27017/test'
os.environ['FLASK_ENV'] = 'testing'
os.environ['DB_NAME'] = 'test_db'
os.environ['COLLECTION_NAME'] = 'test_collection'


@pytest.fixture(scope='session', autouse=True)
def setup_test_environment():
    """Set up test environment before all tests"""
    # Mock MongoDB imports to avoid dependency issues during testing
    sys.modules['pymongo'] = Mock()
    sys.modules['pymongo.errors'] = Mock()
    sys.modules['bson'] = Mock()
    sys.modules['bson.objectid'] = Mock()
    
    # Mock Flask-Limiter to avoid Redis dependency in tests
    sys.modules['flask_limiter'] = Mock()
    sys.modules['flask_limiter.util'] = Mock()


@pytest.fixture
def mock_mongodb():
    """Mock MongoDB collection for testing"""
    mock_collection = Mock()
    mock_collection.estimated_document_count.return_value = 1000
    mock_collection.count_documents.return_value = 100
    mock_collection.find.return_value = []
    mock_collection.aggregate.return_value = []
    mock_collection.insert_one.return_value = Mock(inserted_id='test_id')
    mock_collection.update_one.return_value = Mock(modified_count=1)
    mock_collection.delete_one.return_value = Mock(deleted_count=1)
    return mock_collection


@pytest.fixture
def sample_customer_data():
    """Sample customer data for testing"""
    return {
        'FirstName': 'John',
        'LastName': 'Smith',
        'Email': 'john.smith@example.com',
        'Phone': '555-123-4567',
        'FormattedPostalAddressDescription': '123 Main St, Anytown, ST 12345'
    }


@pytest.fixture
def sample_duplicate_data():
    """Sample duplicate customer data for testing"""
    return {
        'FirstName': 'Jon',  # Typo
        'LastName': 'Smith',
        'Email': 'john.smith@example.com',  # Same email
        'Phone': '555-123-4567',
        'FormattedPostalAddressDescription': '123 Main Street, Anytown, ST 12345'
    }


# Configure pytest
pytest_plugins = []
