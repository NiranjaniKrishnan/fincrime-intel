with cases as (
    select * from {{ ref('int_cases') }}
    where is_enforcement_action
)

select
    -- identity & source
    release_id,
    action_date,
    source_agency,
    title,
    url,
    times_published,

    -- what happened
    action_type,
    entity_name,
    entity_type,

    -- layer 1: predicate offenses
    predicate_offenses,
    -- layer 2: ML / TF overlay
    money_laundering,
    terrorist_financing,
    -- layer 3: sanctions & regulatory
    sanctions_regulatory_violations,
    control_failures,

    -- money & context
    penalty_amount_usd,
    detection_method,
    countries_involved,
    summary,

    -- in scope for financial crime?
    (
        len(list_filter(predicate_offenses, lambda p: p <> 'other')) > 0
        or money_laundering
        or terrorist_financing
        or len(sanctions_regulatory_violations) > 0
    ) as is_fincrime_in_scope,

    -- quality & lineage
    evidence_valid,
    schema_version,
    extraction_model
from cases