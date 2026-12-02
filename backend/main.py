"""Uvicorn entry point for the CYRVANTA SaaS Backend API."""

from backend.api.app import create_app

app = create_app()
