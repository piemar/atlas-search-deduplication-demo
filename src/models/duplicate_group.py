"""Duplicate group and confidence level models."""
from dataclasses import dataclass
from typing import Dict, Any
from enum import Enum


@dataclass(frozen=True)
class ConfidenceLevel:
    """Represents a confidence level for duplicate matches."""
    level: str
    css_class: str
    icon: str
    description: str
    threshold_min: int
    threshold_max: int
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            'level': self.level,
            'class': self.css_class,
            'icon': self.icon,
            'description': self.description
        }


class ConfidenceLevels:
    """Predefined confidence levels."""
    
    HIGH = ConfidenceLevel(
        level="High Confidence",
        css_class="high",
        icon="🚨",
        description="Very likely duplicate - immediate merge candidate",
        threshold_min=70,
        threshold_max=100
    )
    
    MEDIUM = ConfidenceLevel(
        level="Possible Match",
        css_class="medium",
        icon="⚠️",
        description="Potential duplicate - agent review recommended",
        threshold_min=40,
        threshold_max=69
    )
    
    LOW = ConfidenceLevel(
        level="Worth Reviewing",
        css_class="low",
        icon="❓",
        description="Some similarity detected - manual investigation needed",
        threshold_min=0,
        threshold_max=39
    )
    
    @classmethod
    def get_confidence_level(cls, similarity_score: int, max_score: int = 160,
                           high_threshold: int = 70, medium_threshold: int = 40) -> ConfidenceLevel:
        """
        Get confidence level based on similarity score and configurable thresholds.
        
        Args:
            similarity_score: The calculated similarity score
            max_score: Maximum possible similarity score (default 160)
            high_threshold: Percentage threshold for high confidence (default 70%)
            medium_threshold: Percentage threshold for medium confidence (default 40%)
        
        Returns:
            ConfidenceLevel: Appropriate confidence level
        """
        # Convert score to percentage
        percentage = (similarity_score / max_score) * 100
        
        if percentage >= high_threshold:
            return cls.HIGH
        elif percentage >= medium_threshold:
            return cls.MEDIUM
        else:
            return cls.LOW
    
    @classmethod
    def all_levels(cls) -> list[ConfidenceLevel]:
        """Get all confidence levels."""
        return [cls.HIGH, cls.MEDIUM, cls.LOW]


@dataclass
class DuplicateGroup:
    """Represents a group of duplicate customers."""
    master_customer_id: str
    duplicate_customer_ids: list[str]
    group_similarity_score: float
    confidence_level: ConfidenceLevel
    created_at: str
    processing_method: str = 'atlas_search'
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            'master_customer_id': self.master_customer_id,
            'duplicate_customer_ids': self.duplicate_customer_ids,
            'group_size': len(self.duplicate_customer_ids) + 1,
            'group_similarity_score': self.group_similarity_score,
            'confidence_level': self.confidence_level.to_dict(),
            'created_at': self.created_at,
            'processing_method': self.processing_method
        }
    
    @property
    def group_size(self) -> int:
        """Get total group size including master."""
        return len(self.duplicate_customer_ids) + 1
    
    @property
    def is_high_confidence(self) -> bool:
        """Check if this is a high confidence duplicate group."""
        return self.confidence_level.level == 'High Confidence'
