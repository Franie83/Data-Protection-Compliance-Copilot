import os
import pathlib
from dotenv import load_dotenv

# Load any variables declared in the local .env file
load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

class Config:
    """Base flask configurations shared across all deployment environments."""
    SECRET_KEY = os.getenv('SECRET_KEY', 'fallback-secret-key')
    
    # Use instance folder for database (Flask best practice)
    INSTANCE_PATH = os.path.join(BASE_DIR, 'instance')
    DB_PATH = os.path.join(INSTANCE_PATH, 'compliance.db')
    SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URL', f"sqlite:///{DB_PATH}")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    OPENAI_API_KEY = os.getenv('OPENAI_API_KEY')
    CHROMA_PATH = os.getenv('CHROMA_PERSIST_DIR', 'data/chroma_db')
    CHROMA_PERSIST_DIR = CHROMA_PATH
    
    UPLOAD_FOLDER = 'uploads'
    REGULATIONS_FOLDER = 'data/regulations'
    MAX_CONTENT_LENGTH = 32 * 1024 * 1024
    
    REGULATIONS = {
        'edo_digital_policy': 'Edo State Digital Policy',
        'ndpa_2023': 'Nigeria Data Protection Act 2023',
        'ndpr_2019': 'Nigeria Data Protection Regulation 2019'
    }
    
    ALLOWED_EXTENSIONS = {'pdf', 'docx'}

class DevelopmentConfig(Config):
    DEBUG = True

class ProductionConfig(Config):
    DEBUG = False
    TESTING = False

class TestingConfig(Config):
    TESTING = True
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False

config_by_name = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig
}