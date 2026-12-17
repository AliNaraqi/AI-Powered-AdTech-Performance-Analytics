-- Daily delivery metrics and the campaign-day mart.
-- Delivery columns use the impression study day.
-- Conversion credits use the conversion study day.
-- CPA on a row therefore mixes those two bases. See docs/metric_definitions.md.

CREATE OR REPLACE VIEW mart_delivery_daily AS
SELECT
    campaign_id,
    study_day,
    COUNT(*) AS impressions,
    SUM(click) AS clicks,
    SUM(cost) AS spend_proxy,
    100.0 * SUM(click) / NULLIF(COUNT(*), 0) AS ctr_pct,
    SUM(cost) / NULLIF(SUM(click), 0) AS cpc_proxy,
    1000.0 * SUM(cost) / NULLIF(COUNT(*), 0) AS cpm_proxy
FROM fact_impressions
GROUP BY 1, 2;

CREATE OR REPLACE VIEW mart_credits_daily AS
SELECT
    campaign_id,
    conversion_study_day AS study_day,
    SUM(CASE WHEN model = 'last_click' THEN credit ELSE 0 END) AS last_click_conversions,
    SUM(CASE WHEN model = 'first_click' THEN credit ELSE 0 END) AS first_click_conversions,
    SUM(CASE WHEN model = 'linear_click' THEN credit ELSE 0 END) AS linear_conversions,
    SUM(CASE WHEN model = 'advertiser_reported' THEN credit ELSE 0 END) AS advertiser_conversions
FROM fact_attribution_credits
GROUP BY 1, 2;

CREATE OR REPLACE VIEW mart_campaign_daily AS
SELECT
    COALESCE(d.campaign_id, c.campaign_id) AS campaign_id,
    COALESCE(d.study_day, c.study_day) AS study_day,
    COALESCE(d.impressions, 0) AS impressions,
    COALESCE(d.clicks, 0) AS clicks,
    COALESCE(d.spend_proxy, 0) AS spend_proxy,
    CASE
        WHEN COALESCE(d.impressions, 0) = 0 THEN NULL
        ELSE 100.0 * COALESCE(d.clicks, 0) / d.impressions
    END AS ctr_pct,
    CASE
        WHEN COALESCE(d.clicks, 0) = 0 THEN NULL
        ELSE COALESCE(d.spend_proxy, 0) / d.clicks
    END AS cpc_proxy,
    CASE
        WHEN COALESCE(d.impressions, 0) = 0 THEN NULL
        ELSE 1000.0 * COALESCE(d.spend_proxy, 0) / d.impressions
    END AS cpm_proxy,
    COALESCE(c.last_click_conversions, 0) AS last_click_conversions,
    COALESCE(c.first_click_conversions, 0) AS first_click_conversions,
    COALESCE(c.linear_conversions, 0) AS linear_conversions,
    COALESCE(c.advertiser_conversions, 0) AS advertiser_conversions,
    CASE
        WHEN COALESCE(c.last_click_conversions, 0) = 0 THEN NULL
        ELSE COALESCE(d.spend_proxy, 0) / c.last_click_conversions
    END AS cpa_last_click_proxy
FROM mart_delivery_daily d
FULL OUTER JOIN mart_credits_daily c
    ON d.campaign_id = c.campaign_id
   AND d.study_day = c.study_day;
