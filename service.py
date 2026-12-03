import os
import sys
from pathlib import Path

from dotenv import dotenv_values

root = Path(__file__).resolve().parent
folder = dotenv_values(root / ".env").get("TRADEWISE_DATA_DIR")
if folder:
    os.environ.setdefault("TRADEWISE_DATA_DIR", folder)
sys.path.insert(0, str(root / "src"))
from tradewise.server import serve

if __name__ == "__main__":
    serve()
