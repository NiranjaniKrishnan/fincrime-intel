with in_scope_cases as (
    select release_id, predicate_offenses, money_laundering
    from {{ ref('fct_enforcement_actions') }}
    where is_fincrime_in_scope
),

one_row_per_predicate as (
    select
        release_id,
        money_laundering,
        unnest(predicate_offenses) as predicate
    from in_scope_cases
)

select
    predicate,
    count(*)                                                  as cases,
    count_if(money_laundering)                                as ml_charged_cases,
    round(100.0 * count_if(money_laundering) / count(*), 1)   as ml_charge_rate_pct
from one_row_per_predicate
where predicate <> 'other'
group by predicate
order by cases desc