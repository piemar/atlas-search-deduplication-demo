"""Integration tests for API endpoints."""
import pytest
import json
from unittest.mock import Mock, patch
from src.app.main import create_app
from src.models.customer import Customer, DuplicateCandidate, DuplicateResult, CustomerSearchCriteria
from src.models.duplicate_group import ConfidenceLevels


class TestAPIEndpoints:
    """Integration tests for API endpoints."""
    
    @pytest.fixture
    def app(self):
        """Create test application."""
        app = create_app('testing')
        app.config['TESTING'] = True
        return app
    
    @pytest.fixture
    def client(self, app):
        """Create test client."""
        return app.test_client()
    
    @pytest.fixture
    def mock_duplicate_service(self, app):
        """Mock duplicate detection service."""
        mock_service = Mock()
        app.duplicate_service = mock_service
        return mock_service
    
    def test_api_search_success(self, client, mock_duplicate_service):
        """Test successful duplicate search API call."""
        # Setup mock response
        search_criteria = CustomerSearchCriteria(first_name="John", email="john@example.com")
        customer = Customer(first_name="Jon", last_name="Smith", email="john@example.com")
        duplicate = DuplicateCandidate(
            customer=customer,
            similarity_score=120,
            search_score=8.5,
            confidence_level=ConfidenceLevels.HIGH
        )
        
        mock_result = DuplicateResult(
            search_criteria=search_criteria,
            duplicates=[duplicate],
            total_candidates_examined=5,
            search_time_seconds=0.05
        )
        
        mock_duplicate_service.find_duplicates.return_value = mock_result
        
        # Make API request
        response = client.post('/api/search',
                             data=json.dumps({
                                 'first_name': 'John',
                                 'email': 'john@example.com'
                             }),
                             content_type='application/json')
        
        # Verify response
        assert response.status_code == 200
        data = json.loads(response.data)
        
        assert 'duplicates' in data
        assert 'search_criteria' in data
        assert 'total_duplicates' in data
        assert data['total_duplicates'] == 1
        assert data['duplicates'][0]['similarity_score'] == 120
        
        # Verify service was called correctly
        mock_duplicate_service.find_duplicates.assert_called_once()
        call_args = mock_duplicate_service.find_duplicates.call_args
        assert call_args[1]['search_criteria'].first_name == 'John'
        assert call_args[1]['search_criteria'].email == 'john@example.com'
    
    def test_api_search_invalid_json(self, client):
        """Test API search with invalid JSON."""
        response = client.post('/api/search',
                             data='invalid json',
                             content_type='application/json')
        
        assert response.status_code == 400
    
    def test_api_search_no_data(self, client):
        """Test API search with no data."""
        response = client.post('/api/search',
                             data=json.dumps({}),
                             content_type='application/json')
        
        assert response.status_code == 400
        data = json.loads(response.data)
        assert 'error' in data
    
    def test_api_search_invalid_email(self, client):
        """Test API search with invalid email."""
        response = client.post('/api/search',
                             data=json.dumps({
                                 'first_name': 'John',
                                 'email': 'invalid-email'
                             }),
                             content_type='application/json')
        
        assert response.status_code == 400
        data = json.loads(response.data)
        assert 'ValidationError' in data.get('error', '')
    
    def test_api_customer_search_success(self, client, mock_duplicate_service):
        """Test successful customer search API call."""
        # Setup mock response
        customers = [
            Customer(first_name="John", last_name="Smith", email="john1@example.com"),
            Customer(first_name="John", last_name="Doe", email="john2@example.com")
        ]
        
        mock_duplicate_service.find_customers.return_value = customers
        
        # Make API request
        response = client.post('/api/customers/search',
                             data=json.dumps({
                                 'first_name': 'John'
                             }),
                             content_type='application/json')
        
        # Verify response
        assert response.status_code == 200
        data = json.loads(response.data)
        
        assert 'customers' in data
        assert 'total' in data
        assert data['total'] == 2
        assert len(data['customers']) == 2
        
        # Verify service was called correctly
        mock_duplicate_service.find_customers.assert_called_once()
    
    def test_api_get_customer_success(self, client, mock_duplicate_service):
        """Test successful get customer by ID."""
        # Setup mock response
        customer = Customer(
            first_name="John", 
            last_name="Smith", 
            email="john@example.com"
        )
        
        mock_duplicate_service.get_customer_by_id.return_value = customer
        
        # Make API request
        response = client.get('/api/customers/507f1f77bcf86cd799439011')
        
        # Verify response
        assert response.status_code == 200
        data = json.loads(response.data)
        
        assert 'customer' in data
        assert data['customer']['first_name'] == 'John'
        assert data['customer']['email'] == 'john@example.com'
    
    def test_api_get_customer_not_found(self, client, mock_duplicate_service):
        """Test get customer by ID when not found."""
        mock_duplicate_service.get_customer_by_id.return_value = None
        
        response = client.get('/api/customers/507f1f77bcf86cd799439011')
        
        assert response.status_code == 404
        data = json.loads(response.data)
        assert data['error'] == 'CustomerNotFound'
    
    def test_api_get_customer_duplicates_success(self, client, mock_duplicate_service):
        """Test successful get customer duplicates."""
        # Setup mock responses
        customer = Customer(
            first_name="John", 
            last_name="Smith", 
            email="john@example.com"
        )
        
        duplicate = DuplicateCandidate(
            customer=Customer(first_name="Jon", last_name="Smith", email="john@example.com"),
            similarity_score=140,
            search_score=9.2,
            confidence_level=ConfidenceLevels.HIGH
        )
        
        search_criteria = CustomerSearchCriteria(
            first_name="John", last_name="Smith", email="john@example.com"
        )
        
        mock_result = DuplicateResult(
            search_criteria=search_criteria,
            duplicates=[duplicate],
            total_candidates_examined=3,
            search_time_seconds=0.08
        )
        
        mock_duplicate_service.get_customer_by_id.return_value = customer
        mock_duplicate_service.find_duplicates.return_value = mock_result
        
        # Make API request
        response = client.get('/api/customers/507f1f77bcf86cd799439011/duplicates')
        
        # Verify response
        assert response.status_code == 200
        data = json.loads(response.data)
        
        assert 'source_customer' in data
        assert 'duplicates' in data
        assert len(data['duplicates']) == 1
        assert data['source_customer']['first_name'] == 'John'
    
    def test_api_health_success(self, client, mock_duplicate_service):
        """Test successful health check."""
        mock_duplicate_service.test_system_health.return_value = {
            'database': {'status': 'healthy'},
            'atlas_search': {'status': 'healthy'},
            'overall_status': 'healthy'
        }
        
        response = client.get('/api/health')
        
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['overall_status'] == 'healthy'
        assert 'timestamp' in data
        assert 'version' in data
    
    def test_api_health_degraded(self, client, mock_duplicate_service):
        """Test health check with degraded status."""
        mock_duplicate_service.test_system_health.return_value = {
            'database': {'status': 'healthy'},
            'atlas_search': {'status': 'unhealthy'},
            'overall_status': 'degraded'
        }
        
        response = client.get('/api/health')
        
        assert response.status_code == 200  # Still operational
        data = json.loads(response.data)
        assert data['overall_status'] == 'degraded'
    
    def test_api_health_unhealthy(self, client, mock_duplicate_service):
        """Test health check with unhealthy status."""
        mock_duplicate_service.test_system_health.return_value = {
            'database': {'status': 'unhealthy'},
            'atlas_search': {'status': 'unhealthy'},
            'overall_status': 'unhealthy'
        }
        
        response = client.get('/api/health')
        
        assert response.status_code == 503
        data = json.loads(response.data)
        assert data['overall_status'] == 'unhealthy'
    
    def test_api_stats_success(self, client, mock_duplicate_service):
        """Test successful statistics retrieval."""
        mock_duplicate_service.get_statistics.return_value = {
            'total_records': 10000,
            'original_records': 8000,
            'duplicate_records': 2000,
            'duplicate_percentage': 20.0
        }
        
        response = client.get('/api/stats')
        
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['total_records'] == 10000
        assert data['duplicate_percentage'] == 20.0
        assert 'timestamp' in data
    
    def test_api_validate_settings_success(self, client):
        """Test successful settings validation."""
        valid_settings = {
            'similarity_threshold': 50,
            'high_confidence_threshold': 80,
            'medium_confidence_threshold': 50,
            'max_results': 15
        }
        
        response = client.post('/api/settings/validate',
                             data=json.dumps(valid_settings),
                             content_type='application/json')
        
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['valid'] is True
        assert 'validated_settings' in data
    
    def test_api_validate_settings_invalid(self, client):
        """Test settings validation with invalid settings."""
        invalid_settings = {
            'similarity_threshold': 200,  # Too high
            'max_results': 0  # Too low
        }
        
        response = client.post('/api/settings/validate',
                             data=json.dumps(invalid_settings),
                             content_type='application/json')
        
        assert response.status_code == 400
        data = json.loads(response.data)
        assert data['valid'] is False
        assert 'error' in data
    
    def test_api_error_handling(self, client, mock_duplicate_service):
        """Test API error handling."""
        # Setup mock to raise exception
        mock_duplicate_service.find_duplicates.side_effect = Exception("Database error")
        
        response = client.post('/api/search',
                             data=json.dumps({
                                 'first_name': 'John'
                             }),
                             content_type='application/json')
        
        assert response.status_code == 500
        data = json.loads(response.data)
        assert 'error' in data
