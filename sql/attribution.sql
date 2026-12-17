-- Attribution summaries. Credits are fractional assignments, not incremental conversions.

CREATE OR REPLACE VIEW vw_attribution_campaign AS
SELECT
    campaign_id,
    model,
    SUM(credit) AS attributed_conversions,
    COUNT(DISTINCT conversion_id) AS conversions_touched
FROM fact_attribution_credits
GROUP BY 1, 2;

CREATE OR REPLACE VIEW vw_conversion_summary AS
SELECT
    COUNT(*) AS conversions,
    SUM(CASE WHEN included AND n_eligible_clicks > 0 THEN 1 ELSE 0 END) AS conversions_with_eligible_clicks,
    SUM(CASE WHEN included AND n_eligible_clicks = 0 THEN 1 ELSE 0 END) AS no_eligible_click_conversions,
    SUM(CASE WHEN NOT included THEN 1 ELSE 0 END) AS excluded_conversions
FROM fact_conversions;
