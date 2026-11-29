import duckdb

con = duckdb.connect("fincrime.duckdb", read_only=True)

# Cases that were published more than once
con.sql("""
    SELECT left(title, 70) AS case_title, times_published
    FROM int_cases
    WHERE times_published > 1
    ORDER BY times_published DESC
""").show(max_width=200)

# Before vs after
con.sql("""
    SELECT
        (SELECT count(*) FROM stg_extractions) AS releases,
        (SELECT count(*) FROM int_cases)       AS unique_cases
""").show()