import os

import duckdb
from dotenv import load_dotenv

load_dotenv()

DB_PATH = os.getenv("FINCRIME_DB", "md:fincrime")


def connect(read_only=False):
    """Open the fincrime database (MotherDuck by default)."""
    if DB_PATH.startswith("md:"):
        return duckdb.connect(DB_PATH)
    return duckdb.connect(DB_PATH, read_only=read_only)