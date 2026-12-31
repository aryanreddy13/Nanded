"""ASGI entry point: uvicorn whatsapp_integration.main:app --host 127.0.0.1 --port 8002 (from the project folder)"""
import logging

from whatsapp_integration.app import create_whatsapp_app
from whatsapp_integration.config import get_whatsapp_settings

logging.getLogger("httpx").setLevel(logging.WARNING)  # it would write every address with its case number

app = create_whatsapp_app()

if __name__ == "__main__":
    import uvicorn

    cfg = get_whatsapp_settings()
    uvicorn.run(app, host=cfg.wa_host, port=cfg.wa_port)
