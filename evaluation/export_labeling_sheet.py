import duckdb
from pipeline.db import connect

con = connect(read_only=True)
OUTPUT_FILE = "evaluation/labels/heldout_new.csv"

con.sql("""
    SELECT
        e.release_id,
        s.title,
        s.url,
        NULL AS my_is_case,
        NULL AS my_action_type,
        NULL AS my_entity_type,
        NULL AS my_violation_type,
        NULL AS my_penalty_amount_usd,
        NULL AS my_predicates,
        NULL AS my_money_laundering,
        NULL AS my_sanctions_regulatory
    FROM raw_extractions AS e
    JOIN stg_doj_press_releases AS s
        ON e.release_id = s.release_id
    WHERE e.schema_version = 'v2.3'
      AND e.release_id NOT IN (
          SELECT release_id
          FROM read_csv('evaluation/labels/dev_set.csv', header = true, all_varchar = true)
      )
    ORDER BY hash(e.release_id)
    LIMIT 15
""").write_csv(OUTPUT_FILE)
print(f"Created {OUTPUT_FILE} with 15 stories to label")