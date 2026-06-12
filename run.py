import os
from app import create_app, db

# Create the flask app using our custom App Factory pattern
app = create_app()

if __name__ == '__main__':
    # Ensure local directory structures are correctly established
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(os.path.join(app.root_path, '../instance'), exist_ok=True)
    
    # Establish SQLite tables if not already initialized
    with app.app_context():
        # ---------- DEBUG: Check database path and permissions ----------
        import sqlite3
        db_uri = app.config['SQLALCHEMY_DATABASE_URI']
        print(f"Database URI: {db_uri}")
        # Extract file path from sqlite:///...
        if db_uri.startswith('sqlite:///'):
            db_path = db_uri[10:]  # remove 'sqlite:///'
        else:
            db_path = None
        if db_path:
            print(f"Database file path: {db_path}")
            parent_dir = os.path.dirname(db_path)
            print(f"Parent directory: {parent_dir}")
            print(f"Parent exists: {os.path.exists(parent_dir)}")
            print(f"Parent writable: {os.access(parent_dir, os.W_OK)}")
            # Try manual connection
            try:
                conn = sqlite3.connect(db_path)
                conn.close()
                print("✅ Manual SQLite connection successful")
            except Exception as e:
                print(f"❌ Manual SQLite connection failed: {e}")
        else:
            print("Database URI is not sqlite:/// format")
        # ----------------------------------------------------------------
        
        db.create_all()
        print("[Edo Compliance Copilot] Local SQLite tables successfully validated & created.")
        
        # Seed default admin and user accounts if database is fresh
        from app.models import User
        if User.query.count() == 0:
            try:
                admin_user = User(
                    email="admin@edocompliance.gov.ng",
                    full_name="Edo Admin",
                    organization_name="Edo State Digital Innovation Agency",
                    role="admin"
                )
                admin_user.set_password("admin123")
                
                end_user = User(
                    email="compliance_officer@testcompany.com",
                    full_name="Faith Alao",
                    organization_name="Nigeria Tech Corporative",
                    role="user"
                )
                end_user.set_password("user123")
                
                db.session.add(admin_user)
                db.session.add(end_user)
                db.session.commit()
                print("[Edo Compliance Copilot] Seeded initial Admin & standard End User accounts in SQLite.")
            except Exception as e:
                db.session.rollback()
                print(f"[Edo Compliance Copilot] Failed to seed starter accounts: {str(e)}")

    # Port can be configured via environment or fallback safely
    port = int(os.environ.get('PORT', 3000))
    print(f"[Edo Compliance Copilot] Starting development server at http://0.0.0.0:{port}")
    
    app.run(host='0.0.0.0', port=port, debug=True)