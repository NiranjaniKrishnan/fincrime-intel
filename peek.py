import duckdb

con = duckdb.connect("fincrime.duckdb", read_only=True)

# How many cases, and how many are in scope?
con.sql("""
    SELECT
        count(*)                              AS cases,
        count_if(is_fincrime_in_scope)        AS fincrime_cases,
        count_if(NOT is_fincrime_in_scope)    AS other_crime_cases
    FROM fct_enforcement_actions
""").show()

# Your first finding
con.sql("SELECT * FROM mart_ml_by_predicate").show()