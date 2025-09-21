"""Unit tests for validation utilities."""
import pytest
from src.utils.validators import InputValidator
from src.utils.exceptions import ValidationError


class TestInputValidator:
    """Test input validation utilities."""
    
    def test_valid_email(self):
        """Test valid email validation."""
        valid_emails = [
            "test@example.com",
            "user.name@domain.co.uk",
            "test123@test-domain.com",
            "simple@example.org"
        ]
        
        for email in valid_emails:
            result = InputValidator.validate_email(email)
            assert result == email.lower()
    
    def test_invalid_email(self):
        """Test invalid email validation."""
        invalid_emails = [
            "invalid-email",
            "@example.com",
            "test@",
            "test..test@example.com",
            "test@example",
            "a" * 255 + "@example.com"  # Too long
        ]
        
        for email in invalid_emails:
            with pytest.raises(ValidationError):
                InputValidator.validate_email(email)
    
    def test_valid_phone(self):
        """Test valid phone number validation."""
        valid_phones = [
            "555-123-4567",
            "(555) 123-4567",
            "+1-555-123-4567",
            "555.123.4567",
            "5551234567"
        ]
        
        for phone in valid_phones:
            result = InputValidator.validate_phone(phone)
            assert result == phone
    
    def test_invalid_phone(self):
        """Test invalid phone number validation."""
        invalid_phones = [
            "abc-def-ghij",
            "123",
            "1" * 25,  # Too long
            ""
        ]
        
        for phone in invalid_phones:
            with pytest.raises(ValidationError):
                InputValidator.validate_phone(phone)
    
    def test_valid_name(self):
        """Test valid name validation."""
        valid_names = [
            "John",
            "Mary-Jane",
            "O'Connor",
            "Smith Jr.",
            "Jean-Claude"
        ]
        
        for name in valid_names:
            result = InputValidator.validate_name(name)
            assert result == name
    
    def test_invalid_name(self):
        """Test invalid name validation."""
        invalid_names = [
            "John123",
            "Mary@Jane",
            "$mith",
            "A" * 101,  # Too long
            ""
        ]
        
        for name in invalid_names:
            with pytest.raises(ValidationError):
                InputValidator.validate_name(name)
    
    def test_injection_pattern_detection(self):
        """Test injection pattern detection."""
        malicious_inputs = [
            "$where: function() { return true; }",
            "'; DROP TABLE users; --",
            "<script>alert('xss')</script>",
            "javascript:alert(1)",
            "eval(document.cookie)"
        ]
        
        for malicious_input in malicious_inputs:
            with pytest.raises(ValidationError):
                InputValidator.validate_name(malicious_input)
    
    def test_validate_customer_data_success(self):
        """Test successful customer data validation."""
        valid_data = {
            'first_name': 'John',
            'last_name': 'Smith',
            'email': 'john@example.com',
            'phone': '555-123-4567'
        }
        
        result = InputValidator.validate_customer_data(valid_data)
        
        assert result['first_name'] == 'John'
        assert result['last_name'] == 'Smith'
        assert result['email'] == 'john@example.com'
        assert result['phone'] == '555-123-4567'
    
    def test_validate_customer_data_empty(self):
        """Test customer data validation with no fields."""
        with pytest.raises(ValidationError, match="At least one customer field"):
            InputValidator.validate_customer_data({})
    
    def test_validate_customer_data_partial(self):
        """Test customer data validation with partial data."""
        partial_data = {
            'first_name': 'John',
            'email': 'john@example.com'
        }
        
        result = InputValidator.validate_customer_data(partial_data)
        
        assert result['first_name'] == 'John'
        assert result['email'] == 'john@example.com'
        assert 'last_name' not in result
    
    def test_validate_search_settings_success(self):
        """Test successful search settings validation."""
        valid_settings = {
            'similarity_threshold': 50,
            'search_score_threshold': 1.5,
            'high_confidence_threshold': 80,
            'medium_confidence_threshold': 50,
            'max_results': 15,
            'demo_mode': True
        }
        
        result = InputValidator.validate_search_settings(valid_settings)
        
        assert result['similarity_threshold'] == 50
        assert result['search_score_threshold'] == 1.5
        assert result['high_confidence_threshold'] == 80
        assert result['medium_confidence_threshold'] == 50
        assert result['max_results'] == 15
        assert result['demo_mode'] is True
    
    def test_validate_search_settings_invalid_threshold(self):
        """Test search settings validation with invalid thresholds."""
        # Similarity threshold too high
        with pytest.raises(ValidationError, match="between 0 and 160"):
            InputValidator.validate_search_settings({'similarity_threshold': 200})
        
        # Negative search score threshold
        with pytest.raises(ValidationError, match="non-negative"):
            InputValidator.validate_search_settings({'search_score_threshold': -1.0})
        
        # High threshold not greater than medium
        with pytest.raises(ValidationError, match="greater than medium"):
            InputValidator.validate_search_settings({
                'high_confidence_threshold': 60,
                'medium_confidence_threshold': 70
            })
    
    def test_validate_pagination_params(self):
        """Test pagination parameter validation."""
        # Valid parameters
        page, per_page = InputValidator.validate_pagination_params('2', '20')
        assert page == 2
        assert per_page == 20
        
        # Default values
        page, per_page = InputValidator.validate_pagination_params(None, None)
        assert page == 1
        assert per_page == 20
        
        # Invalid parameters
        with pytest.raises(ValidationError):
            InputValidator.validate_pagination_params('0', '20')  # Page must be > 0
        
        with pytest.raises(ValidationError):
            InputValidator.validate_pagination_params('1', '200')  # Per page too high
    
    def test_sanitize_for_logging(self):
        """Test data sanitization for logging."""
        sensitive_data = {
            'name': 'John Smith',
            'password': 'secret123',
            'email': 'john@example.com',
            'long_field': 'A' * 200,
            'token': 'abc123'
        }
        
        sanitized = InputValidator.sanitize_for_logging(sensitive_data)
        
        assert sanitized['name'] == 'John Smith'
        assert sanitized['password'] == '***REDACTED***'
        assert sanitized['email'] == 'john@example.com'
        assert sanitized['long_field'].endswith('...')
        assert sanitized['token'] == '***REDACTED***'
