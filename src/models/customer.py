"""Customer data models."""
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List
from datetime import datetime
from bson import ObjectId


@dataclass
class Customer:
    """Customer data model."""
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    record_type: str = 'original'
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    created_by: Optional[str] = None
    updated_by: Optional[str] = None
    id: Optional[ObjectId] = field(default=None, repr=False)
    
    def __post_init__(self):
        """Post-initialization validation."""
        if not any([self.first_name, self.last_name, self.email, self.phone]):
            raise ValueError("At least one customer field must be provided")
        
        if self.created_at is None:
            self.created_at = datetime.utcnow()
    
    @property
    def _id(self):
        """Expose id as _id for template compatibility."""
        return self.id
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Customer':
        """Create Customer instance from dictionary."""
        # Map database field names to model field names
        field_mapping = {
            'FirstName': 'first_name',
            'LastName': 'last_name',
            'Email': 'email',
            'Phone': 'phone',
            'FormattedPostalAddressDescription': 'address',
            '_id': 'id',
            'createdAt': 'created_at',
            'updatedAt': 'updated_at'
        }
        
        mapped_data = {}
        for db_field, model_field in field_mapping.items():
            if db_field in data:
                mapped_data[model_field] = data[db_field]
        
        # Add remaining fields that don't need mapping
        for field_name in ['record_type', 'created_by', 'updated_by']:
            if field_name in data:
                mapped_data[field_name] = data[field_name]
        
        return cls(**mapped_data)
    
    def to_dict(self, for_database: bool = False) -> Dict[str, Any]:
        """Convert Customer instance to dictionary."""
        if for_database:
            # Map model field names to database field names
            return {
                'FirstName': self.first_name,
                'LastName': self.last_name,
                'Email': self.email,
                'Phone': self.phone,
                'FormattedPostalAddressDescription': self.address,
                'record_type': self.record_type,
                'createdAt': self.created_at.isoformat() if self.created_at and hasattr(self.created_at, 'isoformat') else self.created_at,
                'updatedAt': self.updated_at.isoformat() if self.updated_at and hasattr(self.updated_at, 'isoformat') else self.updated_at,
                'created_by': self.created_by,
                'updated_by': self.updated_by
            }
        else:
            # For API responses and templates
            result = {
                'first_name': self.first_name,
                'last_name': self.last_name,
                'email': self.email,
                'phone': self.phone,
                'address': self.address,
                'record_type': self.record_type,
                'created_at': self.created_at.isoformat() if self.created_at and hasattr(self.created_at, 'isoformat') else self.created_at,
                'updated_at': self.updated_at.isoformat() if self.updated_at and hasattr(self.updated_at, 'isoformat') else self.updated_at,
                'created_by': self.created_by,
                'updated_by': self.updated_by
            }
            
            if self.id:
                result['id'] = str(self.id)
            
            return {k: v for k, v in result.items() if v is not None}
    
    def get_display_name(self) -> str:
        """Get display name for the customer."""
        parts = []
        if self.first_name:
            parts.append(self.first_name)
        if self.last_name:
            parts.append(self.last_name)
        
        if parts:
            return ' '.join(parts)
        elif self.email:
            return self.email
        elif self.phone:
            return self.phone
        else:
            return 'Unknown Customer'
    
    def has_contact_info(self) -> bool:
        """Check if customer has any contact information."""
        return bool(self.email or self.phone)
    
    def is_complete_record(self) -> bool:
        """Check if customer record has complete information."""
        return all([self.first_name, self.last_name, self.email or self.phone])


@dataclass
class CustomerSearchCriteria:
    """Search criteria for finding customers."""
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    
    def __post_init__(self):
        """Post-initialization validation."""
        if not any([self.first_name, self.last_name, self.email, self.phone, self.address]):
            raise ValueError("At least one search criterion must be provided")
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'CustomerSearchCriteria':
        """Create instance from dictionary with validation."""
        # Remove empty fields
        clean_data = {k: v.strip() for k, v in data.items() if v and isinstance(v, str) and v.strip()}
        return cls(**clean_data)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary, excluding None values."""
        return {k: v for k, v in {
            'first_name': self.first_name,
            'last_name': self.last_name,
            'email': self.email,
            'phone': self.phone,
            'address': self.address
        }.items() if v is not None}
    
    def get_search_fields(self) -> List[str]:
        """Get list of fields that have values."""
        fields = []
        for field_name, field_value in self.to_dict().items():
            if field_value:
                fields.append(field_name)
        return fields


@dataclass
class DuplicateCandidate:
    """Represents a potential duplicate customer."""
    customer: Customer
    similarity_score: int
    search_score: float
    confidence_level: 'ConfidenceLevel'
    demo_breakdown: Optional[Dict[str, Any]] = None
    matched_fields: List[str] = field(default_factory=list)
    raw_document: Optional[Dict[str, Any]] = None  # Store raw database document
    
    @property
    def _id(self):
        """Expose customer's _id for template compatibility."""
        return self.customer._id
    
    @property
    def first_name(self):
        """Expose customer's first_name for template compatibility."""
        return self.customer.first_name
    
    @property
    def last_name(self):
        """Expose customer's last_name for template compatibility."""
        return self.customer.last_name
    
    @property
    def email(self):
        """Expose customer's email for template compatibility."""
        return self.customer.email
    
    @property
    def phone(self):
        """Expose customer's phone for template compatibility."""
        return self.customer.phone
    
    @property
    def address(self):
        """Expose customer's address for template compatibility."""
        return self.customer.address
    
    @property
    def record_type(self):
        """Expose customer's record_type for template compatibility."""
        return self.customer.record_type
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API responses."""
        result = self.customer.to_dict()
        result.update({
            'similarity_score': self.similarity_score,
            'search_score': self.search_score,
            'confidence': {
                'level': self.confidence_level.level,
                'class': self.confidence_level.css_class,
                'icon': self.confidence_level.icon,
                'description': self.confidence_level.description
            }
        })
        
        if self.demo_breakdown:
            result['demo_breakdown'] = self.demo_breakdown
        
        return result


@dataclass
class DuplicateResult:
    """Result of duplicate detection operation."""
    search_criteria: CustomerSearchCriteria
    duplicates: List[DuplicateCandidate]
    total_candidates_examined: int
    search_time_seconds: float
    performance_metrics: Dict[str, Any] = field(default_factory=dict)
    demo_info: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    # Atlas Search execution metadata
    execution_stats: Dict[str, Any] = field(default_factory=dict)
    search_metadata: Dict[str, Any] = field(default_factory=dict)
    explain_plan: Optional[Dict[str, Any]] = None
    search_pipeline: Optional[List[Dict[str, Any]]] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API responses."""
        return {
            'search_criteria': self.search_criteria.to_dict(),
            'duplicates': [dup.to_dict() for dup in self.duplicates],
            'total_duplicates': len(self.duplicates),
            'total_candidates_examined': self.total_candidates_examined,
            'search_time_seconds': self.search_time_seconds,
            'performance_metrics': self.performance_metrics,
            'demo_info': self.demo_info,
            'error': self.error
        }
    
    @property
    def has_duplicates(self) -> bool:
        """Check if any duplicates were found."""
        return len(self.duplicates) > 0
    
    @property
    def high_confidence_duplicates(self) -> List[DuplicateCandidate]:
        """Get only high confidence duplicates."""
        return [dup for dup in self.duplicates if dup.confidence_level.level == 'High Confidence']
    
    def get_duplicates_by_confidence(self, confidence_level: str) -> List[DuplicateCandidate]:
        """Get duplicates filtered by confidence level."""
        return [dup for dup in self.duplicates if dup.confidence_level.level == confidence_level]
