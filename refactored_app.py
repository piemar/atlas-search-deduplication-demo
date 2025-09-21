#!/usr/bin/env python3
"""
Refactored Atlas Search Deduplication Application Entry Point
"""
import os
import sys
from dotenv import load_dotenv
from src.app.main import create_app
from src.utils.logging import StructuredLogger

def main():
    """Main entry point for the refactored application."""
    
    # Load environment variables from .env file
    load_dotenv()
    
    # Check if .env file exists
    env_file = '.env'
    if not os.path.exists(env_file):
        print("❌ No .env file found!")
        print("Please copy env.example to .env and configure your MongoDB connection:")
        print("  cp env.example .env")
        print("  # Edit .env with your MongoDB Atlas credentials")
        sys.exit(1)
    
    # Determine environment
    environment = os.getenv('FLASK_ENV', 'development')
    
    try:
        # Create application using factory pattern
        app = create_app(environment)
        
        # Get configuration
        port = int(os.getenv('PORT', 6000))
        host = os.getenv('HOST', '0.0.0.0')
        
        logger = StructuredLogger.get_logger(__name__)
        logger.info(
            "Starting Atlas Search Deduplication Application",
            version=app.version,
            environment=environment,
            port=port,
            host=host
        )
        
        if environment == 'development':
            print("🚀 Starting web application in DEVELOPMENT mode...")
            print(f"🌐 Open your browser to: http://localhost:{port}")
            print("📝 Use Ctrl+C to stop the server")
            app.run(debug=True, host=host, port=port)
        else:
            print("🚀 Starting web application in PRODUCTION mode...")
            print(f"🌐 Server running on: http://{host}:{port}")
            print("📝 Use Ctrl+C to stop the server")
            
            # Use Gunicorn for production
            try:
                from gunicorn.app.wsgiapp import WSGIApplication
                
                class StandaloneApplication(WSGIApplication):
                    def __init__(self, app, options=None):
                        self.options = options or {}
                        self.application = app
                        super().__init__()
                    
                    def load_config(self):
                        for key, value in self.options.items():
                            self.cfg.set(key.lower(), value)
                    
                    def load(self):
                        return self.application
                
                options = {
                    'bind': f'{host}:{port}',
                    'workers': 4,
                    'timeout': 120,
                    'worker_class': 'sync',
                    'max_requests': 1000,
                    'preload_app': True
                }
                
                StandaloneApplication(app, options).run()
                
            except ImportError:
                print("⚠️  Gunicorn not available, falling back to Flask dev server")
                app.run(debug=False, host=host, port=port)
                
    except Exception as e:
        print(f"❌ Failed to start application: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()
