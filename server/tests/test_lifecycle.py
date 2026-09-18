import os
import subprocess
import sys
from pathlib import Path


def test_import_and_application_creation_do_not_initialize_database(tmp_path):
    path = tmp_path / "not-created" / "import.db"
    environment = {**os.environ, "BRANCHVERSE_DB_PATH": str(path), "BRANCHVERSE_SEED_DEMO": "1"}
    server_dir = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, "-c", "import app.main; app.main.create_app()"], cwd=server_dir, env=environment, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert not path.parent.exists()
