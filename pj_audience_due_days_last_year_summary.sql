/*
PJ audience due-day breakdown for the last year.

Window definition:
  PJ activities whose TBL_TMX_ACTIVITY.CreationDt is >= 2025-06-15
  and < 2026-06-15. This matches the CreateDate-first approach used
  for the PJ bolus completion timing analysis.

Grain:
  One row in dbo.TBL_TMX_ACTAUDREQ is one current activity-to-audience
  requirement configuration. DueDays is the configured "days until due"
  value for that audience assignment.
*/

DECLARE @WindowStart datetime = CAST('2025-06-15T00:00:00' AS datetime);
DECLARE @WindowEnd datetime = CAST('2026-06-15T00:00:00' AS datetime);

WITH pj_audience_requirements AS (
    SELECT
        aar.ActivityFK,
        ta.Code AS ActivityCode,
        ta.ActivityName,
        CAST(ta.CreationDt AS datetime) AS ActivityCreateDate,
        aar.AudienceFK,
        aud.Aud_Code AS AudienceCode,
        aud.Aud_Name AS AudienceName,
        aar.DueRule,
        aar.DueDays,
        aar.DueDate,
        aar.PlanDate,
        aar.StartRule,
        aar.StartDate,
        aar.StartDays,
        aar.LstUpd,
        DATEDIFF(DAY, CAST(aar.PlanDate AS date), CAST(aar.DueDate AS date)) AS CalendarDueDaysFromPlanToDue
    FROM dbo.TBL_TMX_ACTAUDREQ aar
    INNER JOIN dbo.TBL_TMX_ACTIVITY ta
        ON ta.Activity_PK = aar.ActivityFK
    LEFT JOIN dbo.TBL_TMX_AUDIENCE aud
        ON aud.Aud_PK = aar.AudienceFK
    WHERE ta.Code LIKE 'PJ%'
      AND ta.CreationDt IS NOT NULL
      AND ta.CreationDt >= @WindowStart
      AND ta.CreationDt < @WindowEnd
      AND ISNULL(aar.ReqInd, 0) = 1
      AND aar.ArchivalDate IS NULL
),
activity_due_day_counts AS (
    SELECT
        ActivityFK,
        ActivityCode,
        DueDays,
        COUNT(*) AS AudienceRequirementRows,
        ROW_NUMBER() OVER (
            PARTITION BY ActivityFK
            ORDER BY COUNT(*) DESC, DueDays
        ) AS DueDaysRankForActivity
    FROM pj_audience_requirements
    GROUP BY ActivityFK, ActivityCode, DueDays
),
dominant_activity_due_days AS (
    SELECT
        DueDays,
        COUNT(*) AS PJActivitiesWhereThisIsDominantDueDays
    FROM activity_due_day_counts
    WHERE DueDaysRankForActivity = 1
    GROUP BY DueDays
),
due_day_rollup AS (
    SELECT
        DueDays,
        COUNT(*) AS AudienceRequirementRows,
        COUNT(DISTINCT ActivityFK) AS DistinctPJActivities,
        COUNT(DISTINCT AudienceFK) AS DistinctAudiences,
        COUNT(DISTINCT DueRule) AS DistinctDueRules,
        MIN(ActivityCreateDate) AS EarliestPJCreateDate,
        MAX(ActivityCreateDate) AS LatestPJCreateDate,
        MIN(PlanDate) AS EarliestPlanDate,
        MAX(PlanDate) AS LatestPlanDate,
        MIN(DueDate) AS EarliestDueDate,
        MAX(DueDate) AS LatestDueDate,
        MIN(CalendarDueDaysFromPlanToDue) AS MinCalendarDueDaysFromPlanToDue,
        MAX(CalendarDueDaysFromPlanToDue) AS MaxCalendarDueDaysFromPlanToDue
    FROM pj_audience_requirements
    GROUP BY DueDays
)
SELECT
    COALESCE(ddr.DueDays, dad.DueDays) AS ConfiguredDueDays,
    CASE
        WHEN COALESCE(ddr.DueDays, dad.DueDays) IS NULL THEN '(no DueDays configured)'
        ELSE CAST(COALESCE(ddr.DueDays, dad.DueDays) AS varchar(20))
    END AS ConfiguredDueDaysLabel,
    ISNULL(ddr.AudienceRequirementRows, 0) AS AudienceRequirementRows,
    CAST(
        ISNULL(ddr.AudienceRequirementRows, 0) * 100.0
        / NULLIF(SUM(ISNULL(ddr.AudienceRequirementRows, 0)) OVER (), 0)
        AS decimal(6,2)
    ) AS AudienceRequirementRowPct,
    ISNULL(ddr.DistinctPJActivities, 0) AS DistinctPJActivities,
    ISNULL(dad.PJActivitiesWhereThisIsDominantDueDays, 0) AS PJActivitiesWhereThisIsDominantDueDays,
    ISNULL(ddr.DistinctAudiences, 0) AS DistinctAudiences,
    ISNULL(ddr.DistinctDueRules, 0) AS DistinctDueRules,
    ddr.EarliestPJCreateDate,
    ddr.LatestPJCreateDate,
    ddr.EarliestPlanDate,
    ddr.LatestPlanDate,
    ddr.EarliestDueDate,
    ddr.LatestDueDate,
    ddr.MinCalendarDueDaysFromPlanToDue,
    ddr.MaxCalendarDueDaysFromPlanToDue
FROM due_day_rollup ddr
FULL OUTER JOIN dominant_activity_due_days dad
    ON (
        dad.DueDays = ddr.DueDays
        OR (dad.DueDays IS NULL AND ddr.DueDays IS NULL)
    )
ORDER BY
    AudienceRequirementRows DESC,
    ConfiguredDueDays;
