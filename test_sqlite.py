import os
import sys
import sqlite3

print("=== SQLite Database Test ===")
print(f"Current working directory: {os.getcwd()}")

# Define potential database paths to test
test_paths = [
    os.path.join(os.getcwd(), 'instance', 'test.db'),
    os.path.join(os.getcwd(), 'compliance.db'),
    os.path.join(os.getcwd(), 'test.db'),
]

for db_path in test_paths:
    print(f"\nTrying: {db_path}")
    parent = os.path.dirname(db_path)
    print(f"  Parent directory: {parent}")
    print(f"  Parent exists: {os.path.exists(parent)}")
    if not os.path.exists(parent):
        print(f"  Creating parent directory...")
        try:
            os.makedirs(parent, exist_ok=True)
            print(f"  ✅ Created {parent}")
        except Exception as e:
            print(f"  ❌ Failed to create: {e}")
    print(f"  Parent writable: {os.access(parent, os.W_OK)}")
    try:
        conn = sqlite3.connect(db_path)
        conn.execute('CREATE TABLE test (id INTEGER)')
        conn.close()
        print(f"  ✅ Success! Database created and writeable.")
        # Clean up
        os.remove(db_path)
        print(f"  Cleaned up test database.")
        print("\n🎉 SQLite is working correctly on your system!")
        break
    except Exception as e:
        print(f"  ❌ Failed: {e}")
else:
    print("\n❌ All paths failed. There is a permissions issue with your user account on this folder.")