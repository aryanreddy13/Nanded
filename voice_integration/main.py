"""ASGI entry point: uvicorn voice_integration.main:app --host 127.0.0.1 --port 8001"""
from voice_integration.app import create_voice_app

app = create_voice_app()
