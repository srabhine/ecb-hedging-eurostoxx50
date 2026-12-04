"""Regenerates the Excel tool, the client note and the README charts."""
import subprocess
import sys
from pathlib import Path

for script in ("build_excel.py", "build_note.py", "build_assets.py"):
    subprocess.run([sys.executable, str(Path(__file__).parent / "src" / script)], check=True)
