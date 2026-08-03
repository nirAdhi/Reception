import os
import sys

# Make the repo root importable so `import voice.app` works.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("CLINIC_API_KEY", "test-key")
os.environ.setdefault("BACKEND_URL", "http://backend.invalid")
