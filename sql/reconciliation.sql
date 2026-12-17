-- Numeric reconciliation join. One internal campaign-day is paired with every
-- report version so a missing version still appears. Diagnostic labels are
-- applied in Python (src/analytics/reconciliation.py), where the delayed-report
-- rule can see both versions. Suspected labels are not the injected truth.

CREATE OR REPLACE VIEW mart_reconciliation AS
WITH ext AS (
    SELECT
        campaign_id,
        day AS study_day,
        report_version,
        COUNT(*) AS report_rows,
        SUM(reported_impressions) AS reported_impressions,
        SUM(reported_clicks) AS reported_clicks,
        SUM(reported_conversions) AS reported_conversions,
        SUM(reported_spend) AS reported_spend
    FROM external_report
    GROUP BY 1, 2, 3
),
internal AS (
    SELECT
        campaign_id,
        study_day,
        impressions AS internal_impressions,
        clicks AS internal_clicks,
        spend_proxy AS internal_spend,
        last_click_conversions AS internal_conversions
    FROM mart_campaign_daily
),
versions AS (
    SELECT DISTINCT report_version FROM external_report
),
grid AS (
    SELECT
        internal.campaign_id,
        internal.study_day,
        versions.report_version,
        internal.internal_impressions,
        internal.internal_clicks,
        internal.internal_spend,
        internal.internal_conversions
    FROM internal
    CROSS JOIN versions
)
SELECT
    COALESCE(grid.campaign_id, ext.campaign_id) AS campaign_id,
    COALESCE(grid.study_day, ext.study_day) AS study_day,
    COALESCE(grid.report_version, ext.report_version) AS report_version,
    COALESCE(ext.report_rows, 0) AS report_rows,
    grid.internal_impressions,
    ext.reported_impressions,
    grid.internal_clicks,
    ext.reported_clicks,
    grid.internal_conversions,
    ext.reported_conversions,
    grid.internal_spend,
    ext.reported_spend
FROM grid
FULL OUTER JOIN ext
    ON grid.campaign_id = ext.campaign_id
   AND grid.study_day = ext.study_day
   AND grid.report_version = ext.report_version;
