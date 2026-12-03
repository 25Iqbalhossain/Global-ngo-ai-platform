"""Root conftest: make `backend/` importable (ngoab, composer, gateway packages)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
