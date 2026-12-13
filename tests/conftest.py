"""Test configuration: isolate data/uploads in a temp dir before the app is imported."""
import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="softeq-test-")
os.environ["SOFTEQ_ENV"] = "development"
os.environ["SOFTEQ_DATA_DIR"] = os.path.join(_tmp, "data")
os.environ["SOFTEQ_UPLOAD_DIR"] = os.path.join(_tmp, "uploads")
os.environ["SOFTEQ_ADMIN_USERNAME"] = "owner"
os.environ["SOFTEQ_ADMIN_PASSWORD"] = "Test-Password-123"
os.environ["SOFTEQ_SECRET_KEY"] = "test-secret-key-test-secret-key-test-secret"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
