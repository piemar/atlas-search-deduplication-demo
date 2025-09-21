"""Unit tests for similarity scoring service."""
import pytest
from src.models.customer import Customer
from src.services.similarity_scoring import SimilarityService
from src.models.duplicate_group import ConfidenceLevels


class TestSimilarityService:
    """Test similarity scoring service."""
    
    @pytest.fixture
    def similarity_service(self):
        """Create similarity service instance."""
        return SimilarityService()
    
    @pytest.fixture
    def customer1(self):
        """Sample customer 1."""
        return Customer(
            first_name="John",
            last_name="Smith",
            email="john.smith@example.com",
            phone="555-123-4567"
        )
    
    @pytest.fixture
    def customer2_exact_match(self):
        """Customer that exactly matches customer1."""
        return Customer(
            first_name="John",
            last_name="Smith",
            email="john.smith@example.com",
            phone="555-123-4567"
        )
    
    @pytest.fixture
    def customer3_partial_match(self):
        """Customer that partially matches customer1."""
        return Customer(
            first_name="Jon",  # Partial match
            last_name="Smith",
            email="john.smith@example.com",
            phone="555-123-4567"
        )
    
    @pytest.fixture
    def customer4_email_username_match(self):
        """Customer with same email username but different domain."""
        return Customer(
            first_name="John",
            last_name="Smith",
            email="john.smith@different.com",  # Same username, different domain
            phone="555-123-4567"
        )
    
    def test_perfect_similarity_score(self, similarity_service, customer1, customer2_exact_match):
        """Test perfect similarity score calculation."""
        score = similarity_service.calculate_similarity_score(customer1, customer2_exact_match)
        
        # Perfect match should get maximum score
        expected_score = (
            40 +  # First name exact
            40 +  # Last name exact
            60 +  # Email exact
            20    # Phone exact
        )
        assert score == expected_score == 160
    
    def test_partial_name_match(self, similarity_service, customer1, customer3_partial_match):
        """Test partial name match scoring."""
        score = similarity_service.calculate_similarity_score(customer1, customer3_partial_match)
        
        expected_score = (
            20 +  # First name partial (Jon/John)
            40 +  # Last name exact
            60 +  # Email exact
            20    # Phone exact
        )
        assert score == expected_score == 140
    
    def test_email_username_match(self, similarity_service, customer1, customer4_email_username_match):
        """Test email username match scoring."""
        score = similarity_service.calculate_similarity_score(customer1, customer4_email_username_match)
        
        expected_score = (
            40 +  # First name exact
            40 +  # Last name exact
            30 +  # Email username match (different domain)
            20    # Phone exact
        )
        assert score == expected_score == 130
    
    def test_no_match(self, similarity_service):
        """Test completely different customers."""
        customer1 = Customer(
            first_name="John",
            last_name="Smith",
            email="john@example.com",
            phone="555-1234"
        )
        
        customer2 = Customer(
            first_name="Jane",
            last_name="Doe",
            email="jane@different.com",
            phone="555-9876"
        )
        
        score = similarity_service.calculate_similarity_score(customer1, customer2)
        assert score == 0
    
    def test_missing_fields(self, similarity_service):
        """Test scoring with missing fields."""
        customer1 = Customer(first_name="John")
        customer2 = Customer(last_name="Smith")
        
        score = similarity_service.calculate_similarity_score(customer1, customer2)
        assert score == 0  # No matching fields
    
    def test_phone_normalization(self, similarity_service):
        """Test phone number normalization."""
        customer1 = Customer(phone="(555) 123-4567")
        customer2 = Customer(phone="555.123.4567")
        
        score = similarity_service.calculate_similarity_score(customer1, customer2)
        assert score == 20  # Should match after normalization
    
    def test_case_insensitive_matching(self, similarity_service):
        """Test case insensitive matching."""
        customer1 = Customer(
            first_name="JOHN",
            last_name="SMITH",
            email="JOHN@EXAMPLE.COM"
        )
        
        customer2 = Customer(
            first_name="john",
            last_name="smith",
            email="john@example.com"
        )
        
        score = similarity_service.calculate_similarity_score(customer1, customer2)
        expected_score = 40 + 40 + 60  # All exact matches despite case differences
        assert score == expected_score
    
    def test_confidence_levels(self, similarity_service):
        """Test confidence level assignment."""
        # High confidence (>70% of 160 = >112)
        high_confidence = similarity_service.get_confidence_level(140)
        assert high_confidence.level == "High Confidence"
        
        # Medium confidence (40-70% of 160 = 64-112)
        medium_confidence = similarity_service.get_confidence_level(80)
        assert medium_confidence.level == "Possible Match"
        
        # Low confidence (<40% of 160 = <64)
        low_confidence = similarity_service.get_confidence_level(30)
        assert low_confidence.level == "Worth Reviewing"
    
    def test_detailed_breakdown(self, similarity_service, customer1, customer3_partial_match):
        """Test detailed similarity breakdown for demo mode."""
        breakdown = similarity_service.calculate_detailed_similarity_breakdown(
            customer1, customer3_partial_match
        )
        
        # Verify structure
        assert 'first_name' in breakdown
        assert 'last_name' in breakdown
        assert 'email' in breakdown
        assert 'phone' in breakdown
        
        # Check first name breakdown
        first_name_breakdown = breakdown['first_name']
        assert first_name_breakdown['score'] == 20  # Partial match
        assert first_name_breakdown['match_type'] == 'partial'
        assert 'John' in first_name_breakdown['value1']
        assert 'Jon' in first_name_breakdown['value2']
        
        # Check exact matches
        email_breakdown = breakdown['email']
        assert email_breakdown['score'] == 60  # Exact match
        assert email_breakdown['match_type'] == 'exact'
