with source as (
    select *
    from {{ source('doj', 'raw_extractions') }}
    where schema_version = '{{ var("schema_version") }}'
),

unpacked as (
    select
        -- who / when / lineage
        release_id,
        source                                                       as source_agency,
        action_date,
        schema_version,
        model                                                        as extraction_model,
        evidence_valid,
        input_tokens,
        output_tokens,

        -- the form, unpacked into typed columns
        (extraction_json ->> '$.is_enforcement_action')::boolean     as is_enforcement_action,
        extraction_json ->> '$.action_type'                          as action_type,
        extraction_json ->> '$.entity_name'                          as entity_name,
        extraction_json ->> '$.entity_type'                          as entity_type,

        -- layer 1: predicate offenses
        from_json(extraction_json -> '$.predicate_offenses', '["VARCHAR"]')
                                                                     as predicate_offenses,
        -- layer 2: ML / TF overlay
        (extraction_json ->> '$.money_laundering')::boolean          as money_laundering,
        (extraction_json ->> '$.terrorist_financing')::boolean       as terrorist_financing,

        -- layer 3: sanctions & regulatory
        from_json(extraction_json -> '$.sanctions_regulatory_violations', '["VARCHAR"]')
                                                                     as sanctions_regulatory_violations,
        from_json(extraction_json -> '$.control_failures', '["VARCHAR"]')
                                                                     as control_failures,

        extraction_json ->> '$.detection_method'                     as detection_method,
        (extraction_json ->> '$.penalty_amount_usd')::double         as penalty_amount_usd,
        from_json(extraction_json -> '$.countries_involved', '["VARCHAR"]')
                                                                     as countries_involved,
        extraction_json ->> '$.summary'                              as summary
    from source
)

select * from unpacked