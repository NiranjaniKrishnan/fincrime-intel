import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

PYTHON = sys.executable                     # this project's Python (inside .venv)
DBT = str(Path(PYTHON).parent / "dbt")      # dbt from the same toolbox
YESTERDAY = str(date.today() - timedelta(days=1))

STEPS = [
    ("Fetch new DOJ releases",          [PYTHON, "-m", "pipeline.ingest_doj"]),
    ("Clean and flag candidates (dbt)", [DBT, "build"]),
    ("Extract with Claude",             [PYTHON, "-m", "pipeline.extract_all"]),
    ("Build analysis tables (dbt)",     [DBT, "build"]),
    ("Write yesterday's brief",         [PYTHON, "-m", "pipeline.build_brief", YESTERDAY]),
    ("Build public website",            [PYTHON, "-m", "pipeline.build_site"]),
]


def log(message):
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {message}", flush=True)


log("=== Pipeline started ===")
start = time.time()

for name, command in STEPS:
    log(f"▶ {name}")
    try:
        subprocess.run(command, check=True)
    except subprocess.CalledProcessError:
        log(f"✗ FAILED at: {name}. Stopping. Later steps were not run.")
        sys.exit(1)
    log(f"✓ {name}")

log(f"=== Pipeline finished in {time.time() - start:.0f}s ===")