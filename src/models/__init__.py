"""Data models for the application."""
from .customer import Customer, CustomerSearchCriteria, DuplicateResult
from .duplicate_group import DuplicateGroup, ConfidenceLevel

__all__ = ['Customer', 'CustomerSearchCriteria', 'DuplicateResult', 'DuplicateGroup', 'ConfidenceLevel']
