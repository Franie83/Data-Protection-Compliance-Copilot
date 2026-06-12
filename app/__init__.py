import os
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from config import config_by_name

# Core global plugin instances
db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = 'auth.login'
login_manager.login_message_category = 'warning'

@login_manager.user_loader
def load_user(user_id):
    """Loads authenticated organizations or individuals by primary ID key."""
    from app.models import User
    try:
        return User.query.get(int(user_id))
    except Exception:
        return None

def create_app(config_name=None):
    """Flask application bootstrap factory."""
    if not config_name:
        config_name = os.environ.get('FLASK_ENV', 'development')
        
    app = Flask(__name__)
    
    # Load settings from chosen environment configuration
    app.config.from_object(config_by_name.get(config_name, config_by_name['default']))
    
    # Initialize extension bindings
    db.init_app(app)
    login_manager.init_app(app)
    
    # 👇 ADD THIS LINE: Create instance folder if it doesn't exist
    os.makedirs(app.instance_path, exist_ok=True)
    
    # Create uploads base storage folder
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    
    # Register application blueprints
    from app.routes.main import bp as main_bp
    from app.routes.auth import bp as auth_bp
    from app.routes.upload import bp as upload_bp
    from app.routes.chat import bp as chat_bp
    from app.routes.analysis import bp as analysis_bp
    from app.routes.admin import bp as admin_bp
    
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(upload_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(analysis_bp)
    app.register_blueprint(admin_bp)
    
    # ---------- CONTEXT PROCESSOR for debug flag ----------
    @app.context_processor
    def inject_debug():
        return dict(debug=app.debug)
    # ------------------------------------------------------
    
    return app