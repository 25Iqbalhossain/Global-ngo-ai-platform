"""Entry point:  uvicorn main:app --host 0.0.0.0 --port 8000   (run from backend/)

Standalone originals still work:
    uvicorn ngoab.standalone:app      # NGOAB Knowledge Assistant only
    uvicorn composer.main:app         # NGO Report Composer only
"""
from gateway.app import create_app

app = create_app()
