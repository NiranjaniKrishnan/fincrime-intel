with extractions as (
    select * from {{ ref('stg_extractions') }}
),

releases as (
    select release_id, title, url, release_date
    from {{ ref('stg_doj_press_releases') }}
),

joined as (
    select
        e.*,
        r.title,
        r.url,
        case
            when e.penalty_amount_usd is not null
                then concat_ws('|', 'penalty', e.action_date, e.action_type, e.penalty_amount_usd)
            else concat_ws('|', 'title', lower(regexp_replace(trim(r.title), '\s+', ' ', 'g')))
        end as case_key
    from extractions as e
    join releases   as r using (release_id)
),

ranked as (
    select
        *,
        row_number() over (
            partition by case_key
            order by action_date, release_id
        ) as copy_number,
        count(*) over (partition by case_key) as times_published
    from joined
)

select * exclude (copy_number)
from ranked
where copy_number = 1