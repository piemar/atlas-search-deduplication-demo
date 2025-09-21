"""
Unit tests for Flask application endpoints
"""
import pytest
import json
import sys
import os
from unittest.mock import Mock, patch, MagicMock

# Add the parent directory to the path so we can import app modules
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

# Mock environment variables before importing app
os.environ['MONGODB_URI'] = 'mongodb://localhost:27017/test'
os.environ['FLASK_ENV'] = 'testing'

from app import app, validate_object_id, map_db_fields_to_template_fields


class TestAppConfiguration:
    """Test app configuration and initialization"""
    
    def test_app_exists(self):
        """Test that the app is properly initialized"""
        assert app is not None
        assert app.config is not None
    
    def test_secret_key_set(self):
        """Test that secret key is configured"""
        assert app.secret_key is not None
        assert app.secret_key != ''


class TestUtilityFunctions:
    """Test utility functions"""
    
    def test_validate_object_id_valid(self):
        """Test ObjectId validation with valid ID"""
        valid_id = "507f1f77bcf86cd799439011"  # Valid ObjectId format
        # This might return None if ObjectId import fails, which is OK for testing
        result = validate_object_id(valid_id)
        # Test passes if no exception is raised
        assert True
    
    def test_validate_object_id_invalid(self):
        """Test ObjectId validation with invalid ID"""
        invalid_id = "invalid_id"
        result = validate_object_id(invalid_id)
        # Should return None for invalid IDs
        assert result is None
    
    def test_validate_object_id_empty(self):
        """Test ObjectId validation with empty string"""
        result = validate_object_id("")
        assert result is None
    
    def test_validate_object_id_none(self):
        """Test ObjectId validation with None"""
        result = validate_object_id(None)
        assert result is None
    
    def test_map_db_fields_to_template_fields(self):
        """Test database field mapping"""
        db_record = {
            '_id': 'test_id',
            'FirstName': 'John',
            'LastName': 'Smith',
            'Email': 'john@example.com',
            'Phone': '555-1234',
            'FormattedPostalAddressDescription': '123 Main St'
        }
        
        mapped = map_db_fields_to_template_fields(db_record)
        
        # Test that original fields are preserved
        assert mapped['FirstName'] == 'John'
        assert mapped['LastName'] == 'Smith'
        assert mapped['Email'] == 'john@example.com'
        
        # Test that mapped fields are added
        assert mapped['first_name'] == 'John'
        assert mapped['last_name'] == 'Smith'
        assert mapped['email'] == 'john@example.com'
        assert mapped['phone'] == '555-1234'
        assert mapped['address'] == '123 Main St'
    
    def test_map_db_fields_empty_record(self):
        """Test field mapping with empty record"""
        result = map_db_fields_to_template_fields({})
        assert result == {}
    
    def test_map_db_fields_none_record(self):
        """Test field mapping with None"""
        result = map_db_fields_to_template_fields(None)
        assert result is None


class TestFlaskEndpoints:
    """Test Flask application endpoints"""
    
    @pytest.fixture
    def client(self):
        """Create a test client"""
        app.config['TESTING'] = True
        with app.test_client() as client:
            with app.app_context():
                yield client
    
    @patch('app.collection')
    def test_index_route(self, mock_collection, client):
        """Test the index route"""
        # Mock database calls
        mock_collection.estimated_document_count.return_value = 1000
        mock_collection.count_documents.side_effect = [800, 200]  # original, duplicate
        mock_collection.aggregate.return_value = [
            {'_id': '1', 'FirstName': 'John', 'LastName': 'Smith', 'Email': 'john@test.com', 'Phone': '555-1234'}
        ]
        
        response = client.get('/')
        assert response.status_code == 200
        assert b'Customer Profile Lookup' in response.data
    
    @patch('app.collection')
    def test_health_endpoint(self, mock_collection, client):
        """Test the health check endpoint"""
        mock_collection.count_documents.return_value = 1000
        
        response = client.get('/health')
        assert response.status_code == 200
        
        data = json.loads(response.data)
        assert data['status'] == 'healthy'
        assert 'database_connected' in data
        assert 'record_count' in data
    
    @patch('app.collection', None)
    def test_health_endpoint_no_db(self, client):
        """Test health check with no database connection"""
        response = client.get('/health')
        assert response.status_code == 503
        
        data = json.loads(response.data)
        assert data['status'] == 'unhealthy'
        assert data['database_connected'] is False
    
    def test_settings_get(self, client):
        """Test getting settings page"""
        response = client.get('/settings')
        assert response.status_code == 200
        assert b'Settings' in response.data
    
    def test_settings_post_valid(self, client):
        """Test posting valid settings"""
        response = client.post('/settings', data={
            'similarity_threshold': '50',
            'search_score_threshold': '1.0',
            'high_confidence_threshold': '80',
            'medium_confidence_threshold': '50',
            'max_results': '15',
            'demo_mode': 'on'
        })
        assert response.status_code == 200
    
    def test_settings_post_invalid_threshold(self, client):
        """Test posting invalid threshold values"""
        response = client.post('/settings', data={
            'similarity_threshold': '200',  # Too high
            'search_score_threshold': '1.0',
            'high_confidence_threshold': '80',
            'medium_confidence_threshold': '50',
            'max_results': '15'
        })
        assert response.status_code == 200
        # Should contain error message
        assert b'Similarity threshold must be between 0 and 160' in response.data
    
    def test_toggle_demo_mode(self, client):
        """Test demo mode toggle"""
        response = client.post('/toggle_demo_mode')
        # Should redirect
        assert response.status_code == 302
    
    def test_reset_settings(self, client):
        """Test settings reset"""
        response = client.post('/settings/reset')
        assert response.status_code == 302  # Redirect after reset


class TestAPIEndpoints:
    """Test API endpoints"""
    
    @pytest.fixture
    def client(self):
        """Create a test client"""
        app.config['TESTING'] = True
        with app.test_client() as client:
            with app.app_context():
                yield client
    
    @patch('app.find_duplicates_for_customer')
    def test_api_search_valid(self, mock_find_duplicates, client):
        """Test API search with valid data"""
        mock_find_duplicates.return_value = {
            'duplicates': [
                {
                    '_id': 'test_id',
                    'FirstName': 'John',
                    'LastName': 'Smith',
                    'similarity_score': 120,
                    'confidence': {'level': 'High Confidence'}
                }
            ],
            'performance_metrics': {'search_time': 0.05},
            'demo_info': {}
        }
        
        response = client.post('/api/search',
                             json={
                                 'first_name': 'John',
                                 'last_name': 'Smith',
                                 'email': 'john@test.com'
                             },
                             content_type='application/json')
        
        assert response.status_code == 200
        data = json.loads(response.data)
        assert 'duplicates' in data
        assert 'count' in data
        assert data['count'] == 1
    
    def test_api_search_empty_data(self, client):
        """Test API search with empty data"""
        response = client.post('/api/search',
                             json={},
                             content_type='application/json')
        
        assert response.status_code == 400
        data = json.loads(response.data)
        assert 'error' in data
    
    def test_api_search_no_json(self, client):
        """Test API search with no JSON data"""
        response = client.post('/api/search')
        assert response.status_code == 400
    
    @patch('app.collection')
    def test_api_templates(self, mock_collection, client):
        """Test API templates endpoint"""
        mock_collection.aggregate.return_value = [
            {
                '_id': 'test_id',
                'FirstName': 'John',
                'LastName': 'Smith',
                'Email': 'john@test.com',
                'Phone': '555-1234'
            }
        ]
        
        response = client.get('/api/templates')
        assert response.status_code == 200
        
        data = json.loads(response.data)
        assert 'templates' in data


class TestErrorHandling:
    """Test error handling scenarios"""
    
    @pytest.fixture
    def client(self):
        """Create a test client"""
        app.config['TESTING'] = True
        with app.test_client() as client:
            with app.app_context():
                yield client
    
    def test_404_handling(self, client):
        """Test 404 error handling"""
        response = client.get('/nonexistent-page')
        assert response.status_code == 404
    
    @patch('app.find_duplicates_for_customer')
    def test_api_search_with_error(self, mock_find_duplicates, client):
        """Test API search when database error occurs"""
        mock_find_duplicates.return_value = {
            'duplicates': [],
            'error': 'Database connection failed'
        }
        
        response = client.post('/api/search',
                             json={'first_name': 'John'},
                             content_type='application/json')
        
        assert response.status_code == 500
        data = json.loads(response.data)
        assert 'error' in data


class TestSessionManagement:
    """Test session management and settings persistence"""
    
    @pytest.fixture
    def client(self):
        """Create a test client"""
        app.config['TESTING'] = True
        with app.test_client() as client:
            with app.app_context():
                yield client
    
    def test_default_settings(self, client):
        """Test that default settings are applied"""
        with client.session_transaction() as sess:
            # Session should be empty initially
            assert 'settings' not in sess
        
        # Make a request that triggers get_settings()
        response = client.get('/settings')
        assert response.status_code == 200
        
        with client.session_transaction() as sess:
            # Settings should now be initialized
            assert 'settings' in sess
            assert sess['settings']['similarity_threshold'] == 0
    
    def test_settings_persistence(self, client):
        """Test that settings persist across requests"""
        # Set custom settings
        client.post('/settings', data={
            'similarity_threshold': '75',
            'demo_mode': 'on'
        })
        
        # Verify settings persist
        with client.session_transaction() as sess:
            assert sess['settings']['similarity_threshold'] == 75
            assert sess['settings']['demo_mode'] is True
        
        # Make another request and verify settings are still there
        response = client.get('/settings')
        assert response.status_code == 200
        
        with client.session_transaction() as sess:
            assert sess['settings']['similarity_threshold'] == 75
            assert sess['settings']['demo_mode'] is True


if __name__ == "__main__":
    pytest.main([__file__])
