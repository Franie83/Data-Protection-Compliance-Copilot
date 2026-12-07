import os

from app import create_app

app = create_app()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    host = os.getenv("HOST", "127.0.0.1")
    debug = bool(app.config.get("DEBUG", False))

    print(f"Starting DPCC Flask development server on http://{host}:{port}")
    app.run(host=host, port=port, debug=debug)
