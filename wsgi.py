"""
wsgi.py - WSGI entry point for Gunicorn.

Gunicorn invocation:
  gunicorn -c gunicorn_config.py wsgi:application

The `application` name is the WSGI callable Gunicorn looks for.
Using the factory pattern keeps tests, local dev, and production consistent.
"""
from app import create_app

application = create_app()
