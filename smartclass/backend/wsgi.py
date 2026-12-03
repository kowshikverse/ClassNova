"""Production WSGI entry point used by Render's Gunicorn server."""
import os

from app import app, init_db, DB_PATH


os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
init_db()
application = app
