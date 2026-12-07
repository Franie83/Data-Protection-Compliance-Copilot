from app import create_app

# WSGI entry point: importing the application must not create or alter
# database tables. Apply schema changes explicitly with Flask-Migrate.
app = create_app()
