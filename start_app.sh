#!/bin/bash
# Atlas Search Deduplication Demo - Application Startup Script
# This script ensures the application starts with proper environment variables

echo "🚀 Atlas Search Deduplication Demo - Starting Application"
echo "=========================================================="

# Check if .env file exists
if [ ! -f .env ]; then
    echo "❌ .env file not found!"
    echo "Please copy env.example to .env and configure your MongoDB connection:"
    echo "  cp env.example .env"
    echo "  # Edit .env with your MongoDB Atlas credentials"
    exit 1
fi

# Set required environment variables for development
export FLASK_SECRET_KEY="dev-secret-key-12345-atlas-search-deduplication-demo"
export FLASK_ENV="development" 
export PORT="8081"
export HOST="0.0.0.0"

echo "✅ Environment configured:"
echo "   - Flask Environment: $FLASK_ENV"
echo "   - Port: $PORT"
echo "   - Host: $HOST"
echo ""

# Kill any existing instances
echo "🧹 Cleaning up existing instances..."
pkill -f "refactored_app.py" 2>/dev/null || true

echo "🚀 Starting Atlas Search Deduplication Application..."
echo "🌐 Open your browser to: http://localhost:$PORT"
echo "📝 Use Ctrl+C to stop the server"
echo ""

# Start the application
python3 refactored_app.py
