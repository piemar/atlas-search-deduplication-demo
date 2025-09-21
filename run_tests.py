#!/usr/bin/env python3
"""
Test runner for the Atlas Search Deduplication Demo
"""
import os
import sys
import subprocess


def run_tests():
    """Run the test suite"""
    print("🧪 Running Atlas Search Deduplication Demo Test Suite")
    print("=" * 60)
    
    # Change to the project directory
    project_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(project_dir)
    
    # Check if pytest is available
    try:
        import pytest
    except ImportError:
        print("❌ pytest not found. Installing required dependencies...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])
        import pytest
    
    # Run tests with coverage
    test_args = [
        "-v",  # Verbose output
        "--tb=short",  # Short traceback format
        "--color=yes",  # Colored output
        "tests/",  # Test directory
    ]
    
    # Add coverage if available
    try:
        import pytest_cov
        test_args.extend([
            "--cov=app",
            "--cov-report=html:htmlcov",
            "--cov-report=term-missing"
        ])
        print("📊 Running tests with coverage analysis")
    except ImportError:
        print("📝 Running tests without coverage (install pytest-cov for coverage)")
    
    print(f"🚀 Executing: pytest {' '.join(test_args)}")
    print("-" * 60)
    
    # Run the tests
    exit_code = pytest.main(test_args)
    
    print("-" * 60)
    if exit_code == 0:
        print("✅ All tests passed!")
        if 'pytest_cov' in sys.modules:
            print("📊 Coverage report generated in htmlcov/index.html")
    else:
        print("❌ Some tests failed!")
    
    return exit_code


if __name__ == "__main__":
    sys.exit(run_tests())
