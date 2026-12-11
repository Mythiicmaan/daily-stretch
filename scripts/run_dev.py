"""Run the app against the FAKE sample data in ./data/sample (development and screenshots).

python scripts/make_sample_data.py --force
python scripts/run_dev.py            # http://localhost:8767
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("STRETCH_DATA_DIR", str(ROOT / "data" / "sample"))
sys.path.insert(0, str(ROOT))

from stretch.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["serve"]))  # no watcher in development
