import duckdb
from dotenv import load_dotenv

load_dotenv()

con = duckdb.connect("md:")
con.execute("CREATE DATABASE IF NOT EXISTS fincrime")
con.execute("USE fincrime")

# ---- 1. Build the two drawers, with their passport rules (primary keys) ----
con.execute("""
    CREATE TABLE IF NOT EXISTS raw_doj_press_releases (
        uuid        VARCHAR PRIMARY KEY,
        title       VARCHAR,
        body        VARCHAR,
        url         VARCHAR,
        date_epoch  BIGINT,
        raw_json    VARCHAR,
        fetched_at  TIMESTAMPTZ
    )
""")
con.execute("""
    CREATE TABLE IF NOT EXISTS raw_extractions (
        release_id      VARCHAR,
        source          VARCHAR,
        action_date     DATE,
        extraction_json VARCHAR,
        evidence_valid  BOOLEAN,
        model           VARCHAR,
        schema_version  VARCHAR,
        input_tokens    INTEGER,
        output_tokens   INTEGER,
        extracted_at    TIMESTAMPTZ,
        PRIMARY KEY (release_id, schema_version)
    )
""")

# ---- 2. Pour the backup in (skipping anything already there) ----
con.execute("""
    INSERT OR IGNORE INTO raw_doj_press_releases
    SELECT * FROM read_parquet('backup_raw_doj.parquet')
""")
con.execute("""
    INSERT OR IGNORE INTO raw_extractions
    SELECT * FROM read_parquet('backup_raw_extractions.parquet')
""")

# ---- 3. Verify: backup counts must equal cloud counts ----
print(con.sql("""
    SELECT 'releases' AS table_name,
           (SELECT count(*) FROM read_parquet('backup_raw_doj.parquet')) AS in_backup,
           (SELECT count(*) FROM raw_doj_press_releases)                 AS in_motherduck
    UNION ALL
    SELECT 'extractions',
           (SELECT count(*) FROM read_parquet('backup_raw_extractions.parquet')),
           (SELECT count(*) FROM raw_extractions)
"""))