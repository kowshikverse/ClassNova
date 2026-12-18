"""Production WSGI entry point used by Render's Gunicorn server."""
import os

from app import app, DB_PATH, init_db

# Ensure the database directory exists
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

# Initialize tables and seed data
init_db()