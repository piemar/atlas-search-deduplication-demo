"""Input validation utilities."""
import re
import logging
from typing import Optional, Dict, Any, List
from bson import ObjectId
from bson.errors import InvalidId
from .exceptions import ValidationError

logger = logging.getLogger(__name__)


class InputValidator:
    """Input validation utilities for security and data integrity."""
    
    # Regex patterns for validation
    # More strict email pattern that rejects consecutive dots and other invalid formats
    EMAIL_PATTERN = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9._%+-]*[a-zA-Z0-9]@[a-zA-Z0-9][a-zA-Z0-9.-]*[a-zA-Z0-9]\.[a-zA-Z]{2,}$|^[a-zA-Z0-9]@[a-zA-Z0-9][a-zA-Z0-9.-]*[a-zA-Z0-9]\.[a-zA-Z]{2,}$')
    PHONE_PATTERN = re.compile(r'^\+?[\d\s\-\(\)\.]{7,20}$')
    NAME_PATTERN = re.compile(r'^[a-zA-Z\s\-\'\.]{1,100}$')
    ALPHANUMERIC_PATTERN = re.compile(r'^[a-zA-Z0-9\s\-_]{1,200}$')
    
    # Dangerous patterns to block
    INJECTION_PATTERNS = [
        re.compile(r'\$where\s*:', re.IGNORECASE),
        re.compile(r'\$regex\s*:', re.IGNORECASE),
        re.compile(r'javascript\s*:', re.IGNORECASE),
        re.compile(r'<script', re.IGNORECASE),
        re.compile(r'eval\s*\(', re.IGNORECASE),
        re.compile(r'function\s*\(', re.IGNORECASE),
    ]
    
    @staticmethod
    def validate_object_id(object_id_string: Optional[str]) -> Optional[ObjectId]:
        """
        Validate and convert a string to ObjectId if possible.
        Returns ObjectId or None if conversion fails.
        """
        if not object_id_string:
            return None
        
        if not isinstance(object_id_string, str):
            logger.warning(f"ObjectId validation failed: not a string - {type(object_id_string)}")
            return None
        
        try:
            return ObjectId(object_id_string)
        except (InvalidId, ValueError) as e:
            logger.warning(f"Invalid ObjectId format: {object_id_string} - {e}")
            return None
    
    @classmethod
    def validate_email(cls, email: Optional[str]) -> Optional[str]:
        """Validate email address format."""
        if not email:
            return None
        
        if not isinstance(email, str):
            raise ValidationError("Email must be a string")
        
        email = email.strip().lower()
        
        if len(email) > 254:  # RFC 5321 limit
            raise ValidationError("Email address too long (max 254 characters)")
        
        # Basic format check
        if '@' not in email or email.count('@') != 1:
            raise ValidationError("Invalid email format")
        
        local, domain = email.split('@')
        
        # Check local part (before @)
        if not local or len(local) > 64:
            raise ValidationError("Invalid email format")
        
        if local.startswith('.') or local.endswith('.') or '..' in local:
            raise ValidationError("Invalid email format")
        
        # Check domain part (after @)
        if not domain or '.' not in domain:
            raise ValidationError("Invalid email format")
        
        if domain.startswith('.') or domain.endswith('.') or '..' in domain:
            raise ValidationError("Invalid email format")
        
        # Use simpler regex for basic character validation
        if not re.match(r'^[a-zA-Z0-9._%+-]+$', local):
            raise ValidationError("Invalid email format")
        
        if not re.match(r'^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$', domain):
            raise ValidationError("Invalid email format")
        
        # Check for injection patterns
        cls._check_injection_patterns(email, "email")
        
        return email
    
    @classmethod
    def validate_phone(cls, phone: Optional[str]) -> Optional[str]:
        """Validate phone number format."""
        if phone is None:
            return None
        
        if phone == "":
            raise ValidationError("Phone number cannot be empty")
        
        if not isinstance(phone, str):
            raise ValidationError("Phone must be a string")
        
        phone = phone.strip()
        
        if len(phone) > 20:
            raise ValidationError("Phone number too long (max 20 characters)")
        
        if not cls.PHONE_PATTERN.match(phone):
            raise ValidationError("Invalid phone number format")
        
        return phone
    
    @classmethod
    def validate_name(cls, name: Optional[str], field_name: str = "name") -> Optional[str]:
        """Validate name fields (first name, last name)."""
        if name is None:
            return None
        
        if name == "":
            raise ValidationError(f"{field_name} cannot be empty")
        
        if not isinstance(name, str):
            raise ValidationError(f"{field_name} must be a string")
        
        name = name.strip()
        
        if len(name) > 100:
            raise ValidationError(f"{field_name} too long (max 100 characters)")
        
        if not cls.NAME_PATTERN.match(name):
            raise ValidationError(f"Invalid {field_name} format (only letters, spaces, hyphens, apostrophes, and periods allowed)")
        
        # Check for injection patterns
        cls._check_injection_patterns(name, field_name)
        
        return name
    
    @classmethod
    def validate_address(cls, address: Optional[str]) -> Optional[str]:
        """Validate address field."""
        if not address:
            return None
        
        if not isinstance(address, str):
            raise ValidationError("Address must be a string")
        
        address = address.strip()
        
        if len(address) > 500:
            raise ValidationError("Address too long (max 500 characters)")
        
        # Allow more characters for addresses but still check for basic injection
        if not re.match(r'^[a-zA-Z0-9\s\-\'\.,#/]{1,500}$', address):
            raise ValidationError("Invalid address format")
        
        # Check for injection patterns
        cls._check_injection_patterns(address, "address")
        
        return address
    
    @classmethod
    def validate_customer_data(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        """Validate complete customer data structure."""
        if not isinstance(data, dict):
            raise ValidationError("Customer data must be a dictionary")
        
        validated_data = {}
        
        # Validate optional fields
        if 'first_name' in data:
            validated_data['first_name'] = cls.validate_name(data['first_name'], 'first_name')
        
        if 'last_name' in data:
            validated_data['last_name'] = cls.validate_name(data['last_name'], 'last_name')
        
        if 'email' in data:
            validated_data['email'] = cls.validate_email(data['email'])
        
        if 'phone' in data:
            validated_data['phone'] = cls.validate_phone(data['phone'])
        
        if 'address' in data:
            validated_data['address'] = cls.validate_address(data['address'])
        
        # Ensure at least one field is provided
        non_empty_fields = [k for k, v in validated_data.items() if v and v.strip()]
        if not non_empty_fields:
            raise ValidationError("At least one customer field must be provided")
        
        return {k: v for k, v in validated_data.items() if v}
    
    @classmethod
    def validate_search_settings(cls, settings: Dict[str, Any]) -> Dict[str, Any]:
        """Validate search settings."""
        if not isinstance(settings, dict):
            raise ValidationError("Settings must be a dictionary")
        
        validated_settings = {}
        
        # Similarity threshold (0-160)
        if 'similarity_threshold' in settings:
            try:
                threshold = int(settings['similarity_threshold'])
                if not 0 <= threshold <= 160:
                    raise ValidationError("Similarity threshold must be between 0 and 160")
                validated_settings['similarity_threshold'] = threshold
            except (ValueError, TypeError):
                raise ValidationError("Similarity threshold must be an integer")
        
        # Search score threshold (>= 0.0)
        if 'search_score_threshold' in settings:
            try:
                threshold = float(settings['search_score_threshold'])
                if threshold < 0.0:
                    raise ValidationError("Search score threshold must be non-negative")
                validated_settings['search_score_threshold'] = threshold
            except (ValueError, TypeError):
                raise ValidationError("Search score threshold must be a number")
        
        # Confidence thresholds (0-100)
        for threshold_name in ['high_confidence_threshold', 'medium_confidence_threshold']:
            if threshold_name in settings:
                try:
                    threshold = int(settings[threshold_name])
                    if not 0 <= threshold <= 100:
                        raise ValidationError(f"{threshold_name} must be between 0 and 100")
                    validated_settings[threshold_name] = threshold
                except (ValueError, TypeError):
                    raise ValidationError(f"{threshold_name} must be an integer")
        
        # Max results (1-50)
        if 'max_results' in settings:
            try:
                max_results = int(settings['max_results'])
                if not 1 <= max_results <= 50:
                    raise ValidationError("Max results must be between 1 and 50")
                validated_settings['max_results'] = max_results
            except (ValueError, TypeError):
                raise ValidationError("Max results must be an integer")
        
        # Demo mode (boolean)
        if 'demo_mode' in settings:
            if isinstance(settings['demo_mode'], str):
                validated_settings['demo_mode'] = settings['demo_mode'].lower() in ('true', '1', 'on', 'yes')
            else:
                validated_settings['demo_mode'] = bool(settings['demo_mode'])
        
        # Validate threshold logic
        if ('high_confidence_threshold' in validated_settings and 
            'medium_confidence_threshold' in validated_settings and
            validated_settings['high_confidence_threshold'] <= validated_settings['medium_confidence_threshold']):
            raise ValidationError("High confidence threshold must be greater than medium confidence threshold")
        
        return validated_settings
    
    @classmethod
    def validate_pagination_params(cls, page: str, per_page: str) -> tuple[int, int]:
        """Validate pagination parameters."""
        try:
            page_num = int(page) if page else 1
            per_page_num = int(per_page) if per_page else 20
        except (ValueError, TypeError):
            raise ValidationError("Page and per_page must be integers")
        
        if page_num < 1:
            raise ValidationError("Page must be greater than 0")
        
        if not 1 <= per_page_num <= 100:
            raise ValidationError("Per page must be between 1 and 100")
        
        return page_num, per_page_num
    
    @classmethod
    def _check_injection_patterns(cls, value: str, field_name: str) -> None:
        """Check for common injection patterns."""
        for pattern in cls.INJECTION_PATTERNS:
            if pattern.search(value):
                logger.warning(f"Potential injection attempt detected in {field_name}: {value[:50]}...")
                raise ValidationError(f"Invalid characters detected in {field_name}")
    
    @staticmethod
    def sanitize_for_logging(data: Dict[str, Any]) -> Dict[str, Any]:
        """Sanitize data for safe logging (remove sensitive information)."""
        sanitized = {}
        
        for key, value in data.items():
            if key.lower() in ['password', 'secret', 'token', 'key']:
                sanitized[key] = '***REDACTED***'
            elif isinstance(value, str) and len(value) > 100:
                sanitized[key] = value[:100] + '...'
            else:
                sanitized[key] = value
        
        return sanitized
