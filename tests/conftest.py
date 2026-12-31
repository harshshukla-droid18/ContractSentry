from pathlib import Path
import os
import sys
import tempfile

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = PROJECT_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Keep all test data isolated from a developer's real local workspace.
TEST_DATA_DIR = Path(tempfile.mkdtemp(prefix="contractsentry-tests-"))
os.environ["CONTRACTSENTRY_DATA_DIR"] = str(TEST_DATA_DIR)
os.environ["CONTRACTSENTRY_DEPLOYMENT_MODE"] = "local"
os.environ.pop("DATABASE_URL", None)

import pytest


@pytest.fixture(autouse=True)
def reset_account_login_throttle():
    from app.main import get_connection
    with get_connection() as conn:
        conn.execute("UPDATE account SET failed_attempts=0, locked_until=NULL, last_failed_at=NULL WHERE id=?", (1,))
    yield
