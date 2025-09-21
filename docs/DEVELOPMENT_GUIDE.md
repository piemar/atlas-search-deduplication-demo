# Development Setup Guide
## Atlas Search Deduplication Platform v2.0

This guide provides comprehensive instructions for setting up a development environment for the Atlas Search Deduplication Platform, including both the legacy monolithic version and the new enterprise refactored architecture.

## 🚀 **Quick Development Setup**

### **Prerequisites**
- **Python 3.9+** (recommended: Python 3.11)
- **Git** for version control
- **MongoDB Atlas** account with M10+ cluster
- **Redis** (optional, for caching development)
- **VS Code** or **PyCharm** (recommended IDEs)

### **1. Clone and Initial Setup**
```bash
# Clone the repository
git clone <repository-url>
cd atlas-search-deduplication-demo

# Check current branch
git branch
# Should show: * python_refactor

# Create development branch
git checkout -b feature/your-feature-name
```

### **2. Python Environment Setup**
```bash
# Create virtual environment
python3.11 -m venv venv

# Activate virtual environment
# On macOS/Linux:
source venv/bin/activate
# On Windows:
venv\Scripts\activate

# Upgrade pip
pip install --upgrade pip

# Install development dependencies
pip install -r requirements-refactored.txt
```

### **3. Environment Configuration**
```bash
# Create development environment file
cp env.example .env.development

# Edit with your settings
nano .env.development
```

**Development `.env` configuration:**
```bash
# Development Environment
FLASK_ENV=development
FLASK_SECRET_KEY=dev-secret-key-change-in-production
HOST=127.0.0.1
PORT=6000

# MongoDB Atlas (Development)
MONGODB_URI=mongodb+srv://dev-user:password@dev-cluster.mongodb.net/?retryWrites=true&w=majority
DB_NAME=dedup_dev
COLLECTION_NAME=customers

# Development Settings
LOG_LEVEL=DEBUG
CACHE_TYPE=SimpleCache
CACHE_DEFAULT_TIMEOUT=300

# Development Data Generation
NUM_RECORDS=50000
DUPLICATE_PERCENTAGE=0.15
BATCH_SIZE=1000
```

### **4. Database Setup**
```bash
# Generate development data
python gen.py --num-records 10000 --duplicate-pct 0.2

# Test database connection
python -c "
from src.services.database import DatabaseService
from src.config.development import DevelopmentConfig

config = DevelopmentConfig()
db_service = DatabaseService(config)
success, message = db_service.test_connection()
print(f'Database test: {\"SUCCESS\" if success else \"FAILED\"} - {message}')
"
```

### **5. Run Development Server**
```bash
# Run refactored application (recommended for new development)
python refactored_app.py

# OR run original monolithic version (for legacy maintenance)
python app.py

# Access application
open http://localhost:6000
```

## 🏗️ **Architecture Deep Dive**

### **Project Structure Overview**
```
atlas-search-deduplication-demo/
├── src/                           # Refactored modular architecture
│   ├── app/                       # Application factory
│   │   └── main.py                # Flask app creation with DI
│   ├── config/                    # Configuration management
│   │   ├── base.py                # Base configuration class
│   │   ├── development.py         # Development settings
│   │   ├── production.py          # Production settings
│   │   └── testing.py             # Test configuration
│   ├── models/                    # Data models
│   │   ├── customer.py            # Customer business objects
│   │   └── duplicate_group.py     # Duplicate detection results
│   ├── services/                  # Business logic services
│   │   ├── database.py            # Database operations
│   │   ├── duplicate_detection.py # Core duplicate detection
│   │   ├── similarity_scoring.py  # Similarity algorithms
│   │   └── search_service.py      # Atlas Search wrapper
│   ├── api/                       # REST API layer
│   │   └── routes.py              # API endpoints
│   ├── web/                       # Web interface
│   │   └── routes.py              # Web routes
│   └── utils/                     # Utilities
│       ├── exceptions.py          # Custom exceptions
│       ├── logging.py             # Structured logging
│       └── validators.py          # Input validation
├── app.py                         # Legacy monolithic application
├── refactored_app.py             # Entry point for refactored app
├── gen.py                        # Data generation script
├── templates/                    # Jinja2 templates
├── static/                       # CSS, JS, images
├── tests/                        # Comprehensive test suite
│   ├── unit/                     # Unit tests
│   ├── integration/              # Integration tests
│   └── conftest.py              # Test configuration
├── docs/                         # Documentation
└── requirements-refactored.txt   # Python dependencies
```

### **Development Workflow**

#### **1. Choose Your Development Path**

**Option A: New Feature Development (Recommended)**
```bash
# Work on the refactored architecture
cd src/
python -m app.main  # or use refactored_app.py
```

**Option B: Legacy Maintenance**
```bash
# Work on the monolithic version
python app.py
```

#### **2. Code Organization Principles**

**Service Layer Pattern**
```python
# src/services/duplicate_detection.py
class DuplicateDetectionService:
    def __init__(self, db_service: DatabaseService, settings: Dict):
        self.db_service = db_service
        self.settings = settings
    
    def find_duplicates(self, criteria: CustomerSearchCriteria) -> DuplicateResult:
        # Business logic here
        pass
```

**Dependency Injection**
```python
# src/app/main.py
def create_app(environment_name: str = None) -> Flask:
    config = get_config(environment_name)
    app = Flask(__name__)
    
    # Initialize services
    db_service = DatabaseService(config)
    duplicate_service = DuplicateDetectionService(db_service, config.DEFAULT_SETTINGS)
    
    # Inject into app context
    app.db_service = db_service
    app.duplicate_service = duplicate_service
    
    return app
```

**Error Handling**
```python
# src/utils/exceptions.py
class ValidationError(Exception):
    def __init__(self, message: str, error_code: str = "VALIDATION_ERROR"):
        self.message = message
        self.error_code = error_code
        super().__init__(self.message)
```

## 🧪 **Testing Framework**

### **Running Tests**
```bash
# Install test dependencies (included in requirements-refactored.txt)
pip install pytest pytest-cov pytest-flask pytest-mock

# Run all tests
pytest tests/ -v

# Run with coverage
pytest tests/ -v --cov=src/ --cov-report=html

# Run specific test categories
pytest tests/unit/ -v                    # Unit tests only
pytest tests/integration/ -v             # Integration tests only
pytest tests/integration/test_api_endpoints.py -v  # Specific test file

# Run tests with detailed output
pytest tests/ -v --tb=long

# Run tests in parallel (faster)
pip install pytest-xdist
pytest tests/ -n auto
```

### **Test Structure**
```python
# tests/unit/test_similarity_scoring.py
import pytest
from src.services.similarity_scoring import SimilarityService
from src.models.customer import Customer

class TestSimilarityService:
    def test_perfect_similarity_score(self, similarity_service):
        customer1 = Customer(first_name="John", last_name="Smith", email="john@example.com")
        customer2 = Customer(first_name="John", last_name="Smith", email="john@example.com")
        
        result = similarity_service.calculate_similarity_score(customer1, customer2)
        
        assert result.score == 160  # Perfect match
        assert result.confidence_level.level == "High Confidence"
```

### **Test Configuration**
```python
# tests/conftest.py
import pytest
from src.app.main import create_app
from src.config.testing import TestingConfig

@pytest.fixture
def app():
    """Create application for testing."""
    app = create_app('testing')
    return app

@pytest.fixture
def client(app):
    """Create test client."""
    return app.test_client()

@pytest.fixture
def sample_customer_data():
    """Sample customer data for testing."""
    return {
        'first_name': 'John',
        'last_name': 'Smith',
        'email': 'john.smith@example.com',
        'phone': '555-123-4567'
    }
```

## 🔧 **Development Tools**

### **Code Quality Tools**
```bash
# Install development tools
pip install black flake8 mypy isort pre-commit

# Format code with Black
black src/ tests/

# Sort imports with isort
isort src/ tests/

# Lint with flake8
flake8 src/ tests/

# Type checking with mypy
mypy src/

# Install pre-commit hooks
pre-commit install
```

### **Pre-commit Configuration**
```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/psf/black
    rev: 23.12.1
    hooks:
      - id: black
  
  - repo: https://github.com/pycqa/flake8
    rev: 6.1.0
    hooks:
      - id: flake8
  
  - repo: https://github.com/pycqa/isort
    rev: 5.13.2
    hooks:
      - id: isort

  - repo: https://github.com/pre-commit/mirrors-mypy
    rev: v1.8.0
    hooks:
      - id: mypy
        additional_dependencies: [types-requests]
```

### **IDE Setup**

**VS Code Configuration (`.vscode/settings.json`):**
```json
{
    "python.defaultInterpreterPath": "./venv/bin/python",
    "python.linting.enabled": true,
    "python.linting.flake8Enabled": true,
    "python.formatting.provider": "black",
    "python.formatting.blackArgs": ["--line-length=100"],
    "python.testing.pytestEnabled": true,
    "python.testing.pytestArgs": ["tests/"],
    "files.exclude": {
        "**/__pycache__": true,
        "**/.pytest_cache": true,
        "**/venv": true
    }
}
```

**PyCharm Configuration:**
1. Set interpreter to `./venv/bin/python`
2. Enable pytest as test runner
3. Configure Black as code formatter
4. Enable flake8 inspections

## 🐛 **Debugging**

### **Development Server Debugging**
```bash
# Run with debug mode
export FLASK_ENV=development
python refactored_app.py

# Enable verbose logging
export LOG_LEVEL=DEBUG
python refactored_app.py
```

### **Database Debugging**
```python
# Test database connection
from src.services.database import DatabaseService
from src.config.development import DevelopmentConfig

config = DevelopmentConfig()
db_service = DatabaseService(config)

# Test connection
success, message = db_service.test_connection()
print(f"Connection: {success} - {message}")

# Test Atlas Search
with db_service.get_collection_context() as collection:
    # Test basic query
    result = list(collection.find().limit(1))
    print(f"Sample document: {result}")
    
    # Test Atlas Search
    pipeline = [{
        "$search": {
            "text": {
                "query": "John",
                "path": "FirstName"
            }
        }
    }, {"$limit": 1}]
    
    search_result = list(collection.aggregate(pipeline))
    print(f"Atlas Search test: {search_result}")
```

### **API Debugging**
```bash
# Test API endpoints
curl -X GET http://localhost:6000/api/health

# Test duplicate search with curl
curl -X POST http://localhost:6000/api/search \
  -H "Content-Type: application/json" \
  -d '{"first_name": "John", "last_name": "Smith"}'

# Check logs
tail -f logs/atlas_search.log
```

## 📝 **Development Best Practices**

### **Code Style Guidelines**
1. **Follow PEP 8** with 100-character line limit
2. **Use type hints** for all function parameters and return values
3. **Write docstrings** for all classes and public methods
4. **Use dependency injection** instead of global variables
5. **Handle errors explicitly** with custom exception classes

### **Git Workflow**
```bash
# Create feature branch
git checkout -b feature/duplicate-detection-improvement

# Make changes and commit frequently
git add -A
git commit -m "feat: improve similarity scoring algorithm"

# Push to remote
git push -u origin feature/duplicate-detection-improvement

# Create pull request when ready
```

### **Commit Message Format**
```
feat: add new similarity scoring algorithm
fix: resolve database connection timeout issue
docs: update API documentation with new endpoints
test: add unit tests for validation service
refactor: extract duplicate detection into service class
```

### **Testing Guidelines**
1. **Write tests first** (TDD approach recommended)
2. **Test business logic** thoroughly with unit tests
3. **Test API endpoints** with integration tests
4. **Mock external dependencies** (database, external APIs)
5. **Aim for 80%+ test coverage**

### **Error Handling Patterns**
```python
# Service layer error handling
class DuplicateDetectionService:
    def find_duplicates(self, criteria: CustomerSearchCriteria) -> DuplicateResult:
        try:
            # Business logic
            results = self._execute_search(criteria)
            return DuplicateResult(duplicates=results)
        except DatabaseConnectionError:
            logger.error("Database connection failed during duplicate search")
            raise
        except Exception as e:
            logger.error("Unexpected error in duplicate detection", error=str(e))
            raise DuplicateDetectionError(f"Duplicate detection failed: {e}")

# API layer error handling
@api_bp.errorhandler(ValidationError)
def handle_validation_error(error: ValidationError):
    return jsonify(error.to_dict()), 400
```

## 🚢 **Local Development vs Production**

### **Development Environment Characteristics**
- **Debug mode enabled** for hot reloading
- **Verbose logging** for troubleshooting
- **Simple cache** (in-memory) for fast iteration
- **Small test dataset** for quick development cycles
- **Mock external services** where appropriate

### **Production Environment Preparation**
- **Environment variables** properly configured
- **Redis caching** enabled for performance
- **Connection pooling** optimized for load
- **Comprehensive logging** with appropriate levels
- **Security headers** and rate limiting enabled

### **Environment Switching**
```bash
# Development
export FLASK_ENV=development
python refactored_app.py

# Production-like testing
export FLASK_ENV=production
export MONGODB_URI="your-staging-cluster-uri"
python refactored_app.py
```

## 📊 **Performance Profiling**

### **Profile Application Performance**
```python
# src/utils/profiling.py
import cProfile
import pstats
from functools import wraps

def profile_function(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        pr = cProfile.Profile()
        pr.enable()
        result = func(*args, **kwargs)
        pr.disable()
        
        stats = pstats.Stats(pr)
        stats.sort_stats('cumulative')
        stats.print_stats(10)  # Top 10 functions
        
        return result
    return wrapper

# Usage
@profile_function
def find_duplicates_for_customer(customer_data):
    # Implementation
    pass
```

### **Monitor Database Performance**
```python
# Add to duplicate detection service
import time

class DuplicateDetectionService:
    def find_duplicates(self, criteria: CustomerSearchCriteria) -> DuplicateResult:
        start_time = time.time()
        
        try:
            # Execute search
            results = self._execute_atlas_search(criteria)
            
            search_time = time.time() - start_time
            logger.info(f"Atlas Search completed in {search_time:.3f}s")
            
            return results
        except Exception as e:
            logger.error(f"Search failed after {time.time() - start_time:.3f}s")
            raise
```

## 🔄 **Hot Reloading Setup**

### **Flask Development Server**
```python
# refactored_app.py
if __name__ == '__main__':
    from src.app.main import create_app
    
    app = create_app('development')
    
    # Enable debug mode for hot reloading
    app.run(
        debug=True,
        host='127.0.0.1',
        port=6000,
        use_reloader=True,  # Enable hot reloading
        use_debugger=True   # Enable interactive debugger
    )
```

### **Watch for Template Changes**
```python
# src/app/main.py
def create_app(environment_name: str = None) -> Flask:
    app = Flask(__name__)
    
    # Enable template auto-reloading in development
    if environment_name == 'development':
        app.config['TEMPLATES_AUTO_RELOAD'] = True
    
    return app
```

## 📚 **Additional Development Resources**

### **Documentation Generation**
```bash
# Install Sphinx for documentation
pip install sphinx sphinx-rtd-theme

# Generate API documentation
sphinx-apidoc -o docs/api src/
sphinx-build -b html docs/ docs/_build/
```

### **Database Management Tools**
```bash
# MongoDB Compass (GUI)
# Download from: https://www.mongodb.com/products/compass

# mongosh (CLI)
mongosh "mongodb+srv://cluster.mongodb.net/dedup_dev" --username your-username

# Use in scripts
python -c "
from src.services.database import DatabaseService
from src.config.development import DevelopmentConfig

config = DevelopmentConfig()
db_service = DatabaseService(config)
with db_service.get_collection_context() as collection:
    count = collection.estimated_document_count()
    print(f'Total documents: {count:,}')
"
```

### **API Testing Tools**
```bash
# Install HTTPie for API testing
pip install httpie

# Test API endpoints
http POST localhost:6000/api/search first_name=John last_name=Smith
http GET localhost:6000/api/health
http GET localhost:6000/api/stats

# Or use curl
curl -X POST http://localhost:6000/api/search \
  -H "Content-Type: application/json" \
  -d '{"first_name": "John", "last_name": "Smith"}'
```

## 🚨 **Troubleshooting Common Issues**

### **1. Database Connection Issues**
```bash
# Test connection
python -c "
from pymongo import MongoClient
try:
    client = MongoClient('your-mongodb-uri', serverSelectionTimeoutMS=5000)
    client.server_info()
    print('✅ Database connection successful')
except Exception as e:
    print(f'❌ Connection failed: {e}')
"
```

**Common solutions:**
- Check MongoDB Atlas IP whitelist
- Verify connection string format
- Confirm database user permissions

### **2. Atlas Search Index Issues**
```bash
# Check if search index exists
python -c "
from src.services.database import DatabaseService
from src.config.development import DevelopmentConfig

config = DevelopmentConfig()
db_service = DatabaseService(config)

with db_service.get_collection_context() as collection:
    # Test simple aggregation
    try:
        result = list(collection.aggregate([{'\$search': {'text': {'query': 'test', 'path': 'FirstName'}}}, {'\$limit': 1}]))
        print('✅ Atlas Search working')
    except Exception as e:
        print(f'❌ Atlas Search failed: {e}')
        print('💡 Make sure to create the search index in MongoDB Atlas UI')
"
```

### **3. Import Path Issues**
```bash
# If you get import errors, ensure PYTHONPATH is set
export PYTHONPATH="${PYTHONPATH}:$(pwd)"

# Or add to your shell profile
echo 'export PYTHONPATH="${PYTHONPATH}:$(pwd)"' >> ~/.bashrc
```

### **4. Port Already in Use**
```bash
# Find process using port 6000
lsof -ti:6000

# Kill process
kill $(lsof -ti:6000)

# Or use different port
export PORT=6001
python refactored_app.py
```

---

## 🎯 **Next Steps for New Developers**

1. **Complete the setup** following this guide
2. **Run the test suite** to ensure everything works
3. **Explore the codebase** starting with `src/app/main.py`
4. **Make a small change** and see it reflected in the browser
5. **Write a test** for your change
6. **Review the API documentation** to understand the endpoints
7. **Read the architecture guide** for deeper technical understanding

**Welcome to the Atlas Search Deduplication Platform development team! 🚀**

---

**Last Updated**: January 2025  
**Architecture Version**: 2.0.0  
**Supported Python**: 3.9 - 3.11
