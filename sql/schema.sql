-- Linear pacing view. Thresholds 0.90 and 1.10 match configs/analytics.yaml.
-- Projected spend is an estimate from the elapsed share of the plan.

CREATE OR REPLACE VIEW mart_campaign_pacing AS
WITH actual AS (
    SELECT
        campaign_id,
        study_day,
        SUM(spend_proxy) AS spend_proxy
    FROM mart_delivery_daily
    GROUP BY 1, 2
),
plan AS (
    SELECT
        campaign_id,
        day AS study_day,
        SUM(planned_spend) AS planned_spend
    FROM campaign_budget
    GROUP BY 1, 2
),
joined AS (
    SELECT
        COALESCE(plan.campaign_id, actual.campaign_id) AS campaign_id,
        COALESCE(plan.study_day, actual.study_day) AS study_day,
        COALESCE(actual.spend_proxy, 0) AS spend_proxy,
        COALESCE(plan.planned_spend, 0) AS planned_spend
    FROM plan
    FULL OUTER JOIN actual
        ON plan.campaign_id = actual.campaign_id
       AND plan.study_day = actual.study_day
),
cum AS (
    SELECT
        campaign_id,
        study_day,
        spend_proxy,
        planned_spend,
        SUM(spend_proxy) OVER (
            PARTITION BY campaign_id ORDER BY study_day
        ) AS cumulative_spend,
        SUM(planned_spend) OVER (
            PARTITION BY campaign_id ORDER BY study_day
        ) AS cumulative_planned,
        SUM(planned_spend) OVER (PARTITION BY campaign_id) AS total_planned,
        COUNT(*) OVER (PARTITION BY campaign_id) AS total_planned_days,
        ROW_NUMBER() OVER (
            PARTITION BY campaign_id ORDER BY study_day
        ) AS elapsed_days
    FROM joined
)
SELECT
    campaign_id,
    study_day,
    spend_proxy,
    planned_spend,
    cumulative_spend,
    cumulative_planned,
    total_planned,
    elapsed_days,
    total_planned_days,
    total_planned * elapsed_days / NULLIF(total_planned_days, 0) AS expected_cumulative_linear,
    CASE
        WHEN total_planned = 0 THEN NULL
        WHEN total_planned * elapsed_days / NULLIF(total_planned_days, 0) = 0 THEN NULL
        ELSE cumulative_spend / (total_planned * elapsed_days / total_planned_days)
    END AS pacing_ratio,
    cumulative_spend / NULLIF(elapsed_days, 0) * total_planned_days AS projected_final_spend,
    CASE
        WHEN total_planned = 0 THEN 'no_plan'
        WHEN total_planned * elapsed_days / NULLIF(total_planned_days, 0) = 0 THEN 'no_plan'
        WHEN cumulative_spend / (total_planned * elapsed_days / total_planned_days) < 0.90 THEN 'under_pacing'
        WHEN cumulative_spend / (total_planned * elapsed_days / total_planned_days) > 1.10 THEN 'over_pacing'
        ELSE 'on_pace'
    END AS pacing_status,
    'estimate from elapsed delivery, not a guaranteed outcome' AS projection_note
FROM cum;
