import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_guarantee_list_is_up_to_date():
    done = subprocess.run(
        [sys.executable, str(ROOT / ".claude/scripts/guarantees.py"), "list", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
