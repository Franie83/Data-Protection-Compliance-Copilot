import os
import sys
import sqlite3
from app import create_app

app = create_app('development')
with app.app_context():
    uri = app.config['SQLALCHEMY_DATABASE_URI']
    print(f"Database URI: {uri}")
    if uri.startswith('sqlite:///'):
        path = uri[10:]
        print(f"Extracted path: {path}")
        parent = os.path.dirname(path)
        print(f"Parent directory: {parent}")
        print(f"Parent exists: {os.path.exists(parent)}")
        print(f"Parent writable: {os.access(parent, os.W_OK)}")
        try:
            conn = sqlite3.connect(path)
            conn.execute('CREATE TABLE test (id int)')
            conn.close()
            print("✅ Manual SQLite connection and write successful")
            # Clean up
            os.remove(path)
        except Exception as e:
            print(f"❌ Manual connection failed: {e}")
    else:
        print("URI is not sqlite:/// format")import os
import sys
import sqlite3
from app import create_app

app = create_app('development')
with app.app_context():
    uri = app.config['SQLALCHEMY_DATABASE_URI']
    print(f"Database URI: {uri}")
    if uri.startswith('sqlite:///'):
        path = uri[10:]
        print(f"Extracted path: {path}")
        parent = os.path.dirname(path)
        print(f"Parent directory: {parent}")
        print(f"Parent exists: {os.path.exists(parent)}")
        print(f"Parent writable: {os.access(parent, os.W_OK)}")
        try:
            conn = sqlite3.connect(path)
            conn.execute('CREATE TABLE test (id int)')
            conn.close()
            print("✅ Manual SQLite connection and write successful")
            # Clean up
            os.remove(path)
        except Exception as e:
            print(f"❌ Manual connection failed: {e}")
    else:
        print("URI is not sqlite:/// format")