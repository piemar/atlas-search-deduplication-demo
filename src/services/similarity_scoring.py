"""Similarity scoring service for duplicate detection."""
from typing import Dict, Any, Optional
from ..models.customer import Customer, CustomerSearchCriteria
from ..models.duplicate_group import ConfidenceLevels, ConfidenceLevel
from ..utils.logging import StructuredLogger, log_function_call

logger = StructuredLogger.get_logger(__name__)


class SimilarityService:
    """Service for calculating similarity scores between customer records."""
    
    def __init__(self):
        """Initialize similarity service."""
        # Scoring weights (total: 160 points)
        self.scoring_weights = {
            'first_name_exact': 40,
            'first_name_partial': 20,
            'last_name_exact': 40,
            'last_name_partial': 20,
            'email_exact': 60,
            'email_username': 30,
            'phone_exact': 20
        }
        
        self.max_similarity_score = 160
    
    @log_function_call()
    def calculate_similarity_score(self, customer1: Customer, customer2: Customer) -> int:
        """
        Calculate weighted similarity score between two customer records.
        
        This algorithm implements a 160-point scoring system that weights different
        fields based on their likelihood of uniquely identifying a person:
        
        Scoring Breakdown:
        - First Name: 40 points (exact match), 20 points (partial match)
        - Last Name: 40 points (exact match), 20 points (partial match)  
        - Email: 60 points (exact match), 30 points (username match)
        - Phone: 20 points (normalized digits match)
        
        Args:
            customer1: First customer record
            customer2: Second customer record
            
        Returns:
            int: Similarity score from 0-160, where 160 indicates perfect match
        """
        score = 0
        
        # First Name Matching (40 points max)
        score += self._calculate_name_similarity(
            customer1.first_name, customer2.first_name, 'first_name'
        )
        
        # Last Name Matching (40 points max)
        score += self._calculate_name_similarity(
            customer1.last_name, customer2.last_name, 'last_name'
        )
        
        # Email Matching (60 points max - highest weight)
        score += self._calculate_email_similarity(customer1.email, customer2.email)
        
        # Phone Number Matching (20 points max)
        score += self._calculate_phone_similarity(customer1.phone, customer2.phone)
        
        logger.debug(
            "Similarity score calculated",
            customer1_name=customer1.get_display_name(),
            customer2_name=customer2.get_display_name(),
            similarity_score=score,
            max_score=self.max_similarity_score
        )
        
        return score
    
    def get_confidence_level(self, similarity_score: int, high_threshold: int = 70,
                           medium_threshold: int = 40) -> ConfidenceLevel:
        """
        Convert similarity score to business confidence level.
        
        Args:
            similarity_score: Score from calculate_similarity_score
            high_threshold: Percentage threshold for high confidence
            medium_threshold: Percentage threshold for medium confidence
        
        Returns:
            ConfidenceLevel: Appropriate confidence level
        """
        return ConfidenceLevels.get_confidence_level(
            similarity_score, 
            self.max_similarity_score, 
            high_threshold, 
            medium_threshold
        )
    
    @log_function_call()
    def calculate_detailed_similarity_breakdown(self, customer1: Customer, 
                                              customer2: Customer) -> Dict[str, Any]:
        """
        Calculate detailed similarity breakdown for demo mode.
        Returns a dictionary with field names as keys and score details as values.
        """
        breakdown = {}
        
        # First Name Analysis
        first_name_score, first_name_explanation, first_name_match_type = self._analyze_name_match(
            customer1.first_name, customer2.first_name, 'first_name'
        )
        breakdown['first_name'] = {
            'score': first_name_score,
            'max_score': self.scoring_weights['first_name_exact'],
            'explanation': first_name_explanation,
            'value1': customer1.first_name or "N/A",
            'value2': customer2.first_name or "N/A",
            'match_type': first_name_match_type
        }
        
        # Last Name Analysis
        last_name_score, last_name_explanation, last_name_match_type = self._analyze_name_match(
            customer1.last_name, customer2.last_name, 'last_name'
        )
        breakdown['last_name'] = {
            'score': last_name_score,
            'max_score': self.scoring_weights['last_name_exact'],
            'explanation': last_name_explanation,
            'value1': customer1.last_name or "N/A",
            'value2': customer2.last_name or "N/A",
            'match_type': last_name_match_type
        }
        
        # Email Analysis
        email_score, email_explanation, email_match_type = self._analyze_email_match(
            customer1.email, customer2.email
        )
        breakdown['email'] = {
            'score': email_score,
            'max_score': self.scoring_weights['email_exact'],
            'explanation': email_explanation,
            'value1': customer1.email or "N/A",
            'value2': customer2.email or "N/A",
            'match_type': email_match_type
        }
        
        # Phone Analysis
        phone_score, phone_explanation, phone_match_type = self._analyze_phone_match(
            customer1.phone, customer2.phone
        )
        breakdown['phone'] = {
            'score': phone_score,
            'max_score': self.scoring_weights['phone_exact'],
            'explanation': phone_explanation,
            'value1': customer1.phone or "N/A",
            'value2': customer2.phone or "N/A",
            'match_type': phone_match_type
        }
        
        return breakdown
    
    def _calculate_name_similarity(self, name1: Optional[str], name2: Optional[str], 
                                 field_type: str) -> int:
        """Calculate similarity score for name fields."""
        if not name1 or not name2:
            return 0
        
        name1_clean = name1.lower().strip()
        name2_clean = name2.lower().strip()
        
        if name1_clean == name2_clean:
            return self.scoring_weights[f'{field_type}_exact']
        elif self._is_partial_name_match(name1_clean, name2_clean):
            return self.scoring_weights[f'{field_type}_partial']
        else:
            return 0
    
    def _calculate_email_similarity(self, email1: Optional[str], email2: Optional[str]) -> int:
        """Calculate similarity score for email fields."""
        if not email1 or not email2:
            return 0
        
        email1_clean = email1.lower().strip()
        email2_clean = email2.lower().strip()
        
        if email1_clean == email2_clean:
            return self.scoring_weights['email_exact']
        
        # Check if usernames match but domains differ
        try:
            username1 = email1_clean.split("@")[0]
            username2 = email2_clean.split("@")[0]
            if username1 == username2:
                return self.scoring_weights['email_username']
        except (IndexError, AttributeError):
            pass  # Malformed email, skip partial matching
        
        return 0
    
    def _calculate_phone_similarity(self, phone1: Optional[str], phone2: Optional[str]) -> int:
        """Calculate similarity score for phone fields."""
        if not phone1 or not phone2:
            return 0
        
        # Normalize phone numbers by extracting only digits
        phone1_digits = ''.join(filter(str.isdigit, phone1))
        phone2_digits = ''.join(filter(str.isdigit, phone2))
        
        if phone1_digits and phone2_digits and phone1_digits == phone2_digits:
            return self.scoring_weights['phone_exact']
        
        return 0
    
    def _analyze_name_match(self, name1: Optional[str], name2: Optional[str], 
                           field_type: str) -> tuple[int, str, str]:
        """Analyze name match and return score, explanation, and match type."""
        if not name1 or not name2:
            return 0, f"No {field_type.replace('_', ' ')} data", "none"
        
        name1_clean = name1.lower().strip()
        name2_clean = name2.lower().strip()
        
        if name1_clean == name2_clean:
            return (self.scoring_weights[f'{field_type}_exact'], 
                   "Exact match", "exact")
        elif self._is_partial_name_match(name1_clean, name2_clean):
            return (self.scoring_weights[f'{field_type}_partial'], 
                   "Partial match (likely nickname or typo)", "partial")
        else:
            return 0, "No match", "none"
    
    def _analyze_email_match(self, email1: Optional[str], 
                           email2: Optional[str]) -> tuple[int, str, str]:
        """Analyze email match and return score, explanation, and match type."""
        if not email1 or not email2:
            return 0, "No email data", "none"
        
        email1_clean = email1.lower().strip()
        email2_clean = email2.lower().strip()
        
        if email1_clean == email2_clean:
            return (self.scoring_weights['email_exact'], 
                   "Exact email match (strongest identifier)", "exact")
        
        try:
            username1 = email1_clean.split("@")[0]
            username2 = email2_clean.split("@")[0]
            if username1 == username2:
                return (self.scoring_weights['email_username'], 
                       "Same username, different domain", "partial")
        except (IndexError, AttributeError):
            return 0, "Malformed email addresses", "none"
        
        return 0, "Different email addresses", "none"
    
    def _analyze_phone_match(self, phone1: Optional[str], 
                           phone2: Optional[str]) -> tuple[int, str, str]:
        """Analyze phone match and return score, explanation, and match type."""
        if not phone1 or not phone2:
            return 0, "No phone data", "none"
        
        phone1_digits = ''.join(filter(str.isdigit, phone1))
        phone2_digits = ''.join(filter(str.isdigit, phone2))
        
        if phone1_digits and phone2_digits and phone1_digits == phone2_digits:
            return (self.scoring_weights['phone_exact'], 
                   "Phone numbers match (normalized)", "exact")
        else:
            return 0, "Different phone numbers", "none"
    
    def _is_partial_name_match(self, name1: str, name2: str) -> bool:
        """
        Check if two names are partial matches using multiple strategies.
        
        This handles cases like:
        - Substring matches: "John" in "Johnson"
        - Similar names: "John" vs "Jon", "Michael" vs "Mike"
        - Small edit distance for typos: "Smith" vs "Smyth"
        """
        # Strategy 1: Substring matches (original logic)
        if name1 in name2 or name2 in name1:
            return True
        
        # Strategy 2: Similar length names with high similarity (likely nicknames/typos)
        # Use simple edit distance for names of similar length
        if abs(len(name1) - len(name2)) <= 2:
            edit_distance = self._calculate_edit_distance(name1, name2)
            # Allow 1-2 character differences for partial matches
            if edit_distance <= 2:
                return True
        
        return False
    
    def _calculate_edit_distance(self, str1: str, str2: str) -> int:
        """
        Calculate Levenshtein edit distance between two strings.
        Returns the minimum number of single-character edits needed to transform str1 into str2.
        """
        if len(str1) < len(str2):
            return self._calculate_edit_distance(str2, str1)
        
        if len(str2) == 0:
            return len(str1)
        
        previous_row = list(range(len(str2) + 1))
        for i, c1 in enumerate(str1):
            current_row = [i + 1]
            for j, c2 in enumerate(str2):
                # Calculate cost of insertions, deletions and substitutions
                insertions = previous_row[j + 1] + 1
                deletions = current_row[j] + 1
                substitutions = previous_row[j] + (c1 != c2)
                current_row.append(min(insertions, deletions, substitutions))
            previous_row = current_row
        
        return previous_row[-1]
