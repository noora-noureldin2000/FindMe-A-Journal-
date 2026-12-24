import os
import tempfile

# Keep tests isolated from the user's real API cache.
os.environ.setdefault("FINDME_CACHE_DIR", tempfile.mkdtemp(prefix="findme_test_cache_"))
