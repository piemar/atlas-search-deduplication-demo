"""
Unit tests for similarity scoring algorithms
"""
import pytest
import sys
import os

# Add the parent directory to the path so we can import app modules
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from app import calculate_similarity_score, get_confidence_level


class TestSimilarityScoring:
    """Test the similarity scoring algorithm"""
    
    def test_perfect_match(self):
        """Test perfect match gets maximum score"""
        doc1 = {
            "FirstName": "John",
            "LastName": "Smith", 
            "Email": "john.smith@gmail.com",
            "Phone": "555-1234"
        }
        doc2 = {
            "FirstName": "John",
            "LastName": "Smith",
            "Email": "john.smith@gmail.com", 
            "Phone": "555-1234"
        }
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 160  # 40 + 40 + 60 + 20 = 160
    
    def test_name_exact_match(self):
        """Test exact name matches"""
        doc1 = {"FirstName": "John", "LastName": "Smith", "Email": "", "Phone": ""}
        doc2 = {"FirstName": "John", "LastName": "Smith", "Email": "", "Phone": ""}
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 80  # 40 + 40 = 80
    
    def test_name_partial_match(self):
        """Test partial name matches"""
        doc1 = {"FirstName": "Jon", "LastName": "Smith", "Email": "", "Phone": ""}
        doc2 = {"FirstName": "Jonathan", "LastName": "Smithson", "Email": "", "Phone": ""}
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 40  # 20 (partial first) + 20 (partial last) = 40
    
    def test_email_exact_match(self):
        """Test exact email match"""
        doc1 = {"FirstName": "", "LastName": "", "Email": "john@gmail.com", "Phone": ""}
        doc2 = {"FirstName": "", "LastName": "", "Email": "john@gmail.com", "Phone": ""}
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 60  # Exact email match
    
    def test_email_username_match(self):
        """Test email username match with different domains"""
        doc1 = {"FirstName": "", "LastName": "", "Email": "john.smith@gmail.com", "Phone": ""}
        doc2 = {"FirstName": "", "LastName": "", "Email": "john.smith@yahoo.com", "Phone": ""}
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 30  # Username match only
    
    def test_phone_match(self):
        """Test phone number matching with normalization"""
        doc1 = {"FirstName": "", "LastName": "", "Email": "", "Phone": "(555) 123-4567"}
        doc2 = {"FirstName": "", "LastName": "", "Email": "", "Phone": "555-123-4567"}
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 20  # Normalized phone match
    
    def test_no_match(self):
        """Test completely different records"""
        doc1 = {
            "FirstName": "John",
            "LastName": "Smith",
            "Email": "john@gmail.com",
            "Phone": "555-1234"
        }
        doc2 = {
            "FirstName": "Jane", 
            "LastName": "Doe",
            "Email": "jane@yahoo.com",
            "Phone": "555-5678"
        }
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 0  # No matches
    
    def test_case_insensitive_matching(self):
        """Test that matching is case insensitive"""
        doc1 = {"FirstName": "JOHN", "LastName": "SMITH", "Email": "JOHN@GMAIL.COM", "Phone": ""}
        doc2 = {"FirstName": "john", "LastName": "smith", "Email": "john@gmail.com", "Phone": ""}
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 140  # 40 + 40 + 60 = 140
    
    def test_empty_fields(self):
        """Test handling of empty/missing fields"""
        doc1 = {"FirstName": "John", "LastName": "", "Email": "", "Phone": ""}
        doc2 = {"FirstName": "John", "LastName": "", "Email": "", "Phone": ""}
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 40  # Only first name match
    
    def test_malformed_email(self):
        """Test handling of malformed email addresses"""
        doc1 = {"FirstName": "", "LastName": "", "Email": "invalid-email", "Phone": ""}
        doc2 = {"FirstName": "", "LastName": "", "Email": "invalid-email", "Phone": ""}
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 60  # Still exact match even if malformed


class TestConfidenceLevel:
    """Test confidence level calculations"""
    
    def test_high_confidence(self):
        """Test high confidence threshold"""
        confidence = get_confidence_level(120)  # 75% of 160
        assert confidence['level'] == "High Confidence"
        assert confidence['class'] == "high"
        assert confidence['icon'] == "🚨"
    
    def test_possible_match(self):
        """Test medium confidence threshold"""  
        confidence = get_confidence_level(80)  # 50% of 160
        assert confidence['level'] == "Possible Match"
        assert confidence['class'] == "medium"
        assert confidence['icon'] == "⚠️"
    
    def test_worth_reviewing(self):
        """Test low confidence threshold"""
        confidence = get_confidence_level(32)  # 20% of 160
        assert confidence['level'] == "Worth Reviewing"
        assert confidence['class'] == "low" 
        assert confidence['icon'] == "❓"
    
    def test_boundary_conditions(self):
        """Test boundary conditions for confidence levels"""
        # Test exactly at 70% threshold (112 points)
        confidence_70 = get_confidence_level(112)
        assert confidence_70['level'] == "High Confidence"
        
        # Test just below 70% threshold  
        confidence_69 = get_confidence_level(111)
        assert confidence_69['level'] == "Possible Match"
        
        # Test exactly at 40% threshold (64 points)
        confidence_40 = get_confidence_level(64)
        assert confidence_40['level'] == "Possible Match"
        
        # Test just below 40% threshold
        confidence_39 = get_confidence_level(63)
        assert confidence_39['level'] == "Worth Reviewing"
    
    def test_zero_score(self):
        """Test zero similarity score"""
        confidence = get_confidence_level(0)
        assert confidence['level'] == "Worth Reviewing"
        assert confidence['class'] == "low"
    
    def test_maximum_score(self):
        """Test maximum similarity score"""
        confidence = get_confidence_level(160)
        assert confidence['level'] == "High Confidence"
        assert confidence['class'] == "high"


class TestEdgeCases:
    """Test edge cases and error conditions"""
    
    def test_none_values(self):
        """Test handling of None values"""
        doc1 = {"FirstName": None, "LastName": None, "Email": None, "Phone": None}
        doc2 = {"FirstName": "John", "LastName": "Smith", "Email": "john@gmail.com", "Phone": "555-1234"}
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 0  # Should handle None gracefully
    
    def test_missing_fields(self):
        """Test handling of missing dictionary keys"""
        doc1 = {}  # Empty dictionary
        doc2 = {"FirstName": "John", "LastName": "Smith", "Email": "john@gmail.com", "Phone": "555-1234"}
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 0  # Should handle missing keys gracefully
    
    def test_whitespace_handling(self):
        """Test handling of whitespace in fields"""
        doc1 = {"FirstName": "  John  ", "LastName": "  Smith  ", "Email": "  john@gmail.com  ", "Phone": ""}
        doc2 = {"FirstName": "John", "LastName": "Smith", "Email": "john@gmail.com", "Phone": ""}
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 140  # Should trim whitespace and match
    
    def test_numeric_strings(self):
        """Test handling of numeric strings in name fields"""
        doc1 = {"FirstName": "John123", "LastName": "Smith456", "Email": "", "Phone": ""}
        doc2 = {"FirstName": "John123", "LastName": "Smith456", "Email": "", "Phone": ""}
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 80  # Should handle numeric strings
    
    def test_unicode_characters(self):
        """Test handling of unicode characters"""
        doc1 = {"FirstName": "José", "LastName": "García", "Email": "", "Phone": ""}
        doc2 = {"FirstName": "José", "LastName": "García", "Email": "", "Phone": ""}
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 80  # Should handle unicode correctly
    
    def test_very_long_strings(self):
        """Test handling of very long strings"""
        long_name = "A" * 1000
        doc1 = {"FirstName": long_name, "LastName": "Smith", "Email": "", "Phone": ""}
        doc2 = {"FirstName": long_name, "LastName": "Smith", "Email": "", "Phone": ""}
        
        score = calculate_similarity_score(doc1, doc2)
        assert score == 80  # Should handle long strings
    
    def test_special_characters_in_phone(self):
        """Test phone numbers with various formatting"""
        test_cases = [
            ("555-123-4567", "5551234567", 20),
            ("(555) 123-4567", "555.123.4567", 20),
            ("+1-555-123-4567", "15551234567", 20),
            ("555 123 4567", "555-123-4567", 20),
        ]
        
        for phone1, phone2, expected_score in test_cases:
            doc1 = {"FirstName": "", "LastName": "", "Email": "", "Phone": phone1}
            doc2 = {"FirstName": "", "LastName": "", "Email": "", "Phone": phone2}
            
            score = calculate_similarity_score(doc1, doc2)
            assert score == expected_score, f"Phone comparison failed: {phone1} vs {phone2}"


if __name__ == "__main__":
    pytest.main([__file__])
