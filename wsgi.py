import os
from app import create_app, db

app = create_app()

# Initialize tables inside the production app context
with app.app_context():
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    db.create_all()

if __name__ == '__main__':
    app.run()
