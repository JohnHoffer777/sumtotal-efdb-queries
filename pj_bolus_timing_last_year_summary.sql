DECLARE @WindowStart datetime = CAST('2025-06-15T00:00:00' AS datetime);
DECLARE @WindowEnd datetime = CAST('2026-06-15T00:00:00' AS datetime);

WITH pj_activities AS (
    SELECT DISTINCT
        da.DimActivityId,
        COALESCE(NULLIF(da.ActivityCode, ''), NULLIF(ta.Code, '')) AS ActivityCode,
        COALESCE(NULLIF(da.ActivityName, ''), NULLIF(ta.ActivityName, ''), '(Unnamed Activity)') AS ActivityName
    FROM Analytics.DimActivity da
    LEFT JOIN dbo.TBL_TMX_ACTIVITY ta
        ON ta.Activity_PK = da.SourceID
    WHERE COALESCE(NULLIF(da.ActivityCode, ''), NULLIF(ta.Code, '')) LIKE 'PJ%'
),
learner_first AS (
    SELECT
        pa.DimActivityId,
        pa.ActivityCode,
        pa.ActivityName,
        COALESCE(
            CAST(faa.EmployeeSourceId AS varchar(64)),
            CAST(de.SourceId AS varchar(64)),
            CAST(faa.DimEmployeeId AS varchar(64))
        ) AS LearnerId,
        MIN(CAST(faa.StartDate AS datetime)) AS FirstLearnerStart
    FROM pj_activities pa
    INNER JOIN Analytics.FactActivityAttempt faa
        ON faa.DimActivityId = pa.DimActivityId
    LEFT JOIN Analytics.DimEmployee de
        ON de.DimEmployeeID = faa.DimEmployeeId
    WHERE faa.StartDate IS NOT NULL
      AND COALESCE(
            CAST(faa.EmployeeSourceId AS varchar(64)),
            CAST(de.SourceId AS varchar(64)),
            CAST(faa.DimEmployeeId AS varchar(64))
          ) IS NOT NULL
    GROUP BY
        pa.DimActivityId,
        pa.ActivityCode,
        pa.ActivityName,
        COALESCE(
            CAST(faa.EmployeeSourceId AS varchar(64)),
            CAST(de.SourceId AS varchar(64)),
            CAST(faa.DimEmployeeId AS varchar(64))
        )
),
activity_first AS (
    SELECT
        DimActivityId,
        ActivityCode,
        ActivityName,
        MIN(FirstLearnerStart) AS FirstActivityStart,
        COUNT(*) AS DistinctLearnersEver
    FROM learner_first
    GROUP BY DimActivityId, ActivityCode, ActivityName
),
activity_scope AS (
    SELECT *
    FROM activity_first
    WHERE FirstActivityStart >= @WindowStart
      AND FirstActivityStart < @WindowEnd
      AND DistinctLearnersEver >= 2
),
offsets_all AS (
    SELECT
        activity_scope.DimActivityId,
        activity_scope.ActivityCode,
        activity_scope.ActivityName,
        activity_scope.FirstActivityStart,
        activity_scope.DistinctLearnersEver,
        DATEDIFF(SECOND, activity_scope.FirstActivityStart, learner_first.FirstLearnerStart) / 86400.0 AS DaysAfterFirst
    FROM activity_scope
    INNER JOIN learner_first
        ON learner_first.DimActivityId = activity_scope.DimActivityId
    WHERE learner_first.FirstLearnerStart < @WindowEnd
),
offsets_after_first AS (
    SELECT *
    FROM offsets_all
    WHERE DaysAfterFirst > 0
),
activity_metrics_all AS (
    SELECT DISTINCT
        DimActivityId,
        ActivityCode,
        ActivityName,
        FirstActivityStart,
        DistinctLearnersEver,
        COUNT(*) OVER (PARTITION BY DimActivityId) AS ObservedLearnersThroughWindow,
        PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY DaysAfterFirst) OVER (PARTITION BY DimActivityId) AS MedianDaysIncludingFirst,
        PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY DaysAfterFirst) OVER (PARTITION BY DimActivityId) AS P75DaysIncludingFirst,
        PERCENTILE_CONT(0.80) WITHIN GROUP (ORDER BY DaysAfterFirst) OVER (PARTITION BY DimActivityId) AS P80DaysIncludingFirst,
        PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY DaysAfterFirst) OVER (PARTITION BY DimActivityId) AS P90DaysIncludingFirst,
        MAX(DaysAfterFirst) OVER (PARTITION BY DimActivityId) AS MaxDaysIncludingFirst
    FROM offsets_all
),
activity_metrics_after_first AS (
    SELECT DISTINCT
        DimActivityId,
        COUNT(*) OVER (PARTITION BY DimActivityId) AS OtherLearnersThroughWindow,
        PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY DaysAfterFirst) OVER (PARTITION BY DimActivityId) AS MedianDaysAfterFirst,
        PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY DaysAfterFirst) OVER (PARTITION BY DimActivityId) AS P75DaysAfterFirst,
        PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY DaysAfterFirst) OVER (PARTITION BY DimActivityId) AS P90DaysAfterFirst
    FROM offsets_after_first
),
per_activity AS (
    SELECT
        activity_metrics_all.DimActivityId,
        activity_metrics_all.ActivityCode,
        activity_metrics_all.ActivityName,
        activity_metrics_all.FirstActivityStart,
        activity_metrics_all.DistinctLearnersEver,
        activity_metrics_all.ObservedLearnersThroughWindow,
        ISNULL(activity_metrics_after_first.OtherLearnersThroughWindow, 0) AS OtherLearnersThroughWindow,
        activity_metrics_all.MedianDaysIncludingFirst,
        activity_metrics_after_first.MedianDaysAfterFirst,
        activity_metrics_all.P75DaysIncludingFirst,
        activity_metrics_all.P80DaysIncludingFirst,
        activity_metrics_all.P90DaysIncludingFirst,
        activity_metrics_all.MaxDaysIncludingFirst
    FROM activity_metrics_all
    LEFT JOIN activity_metrics_after_first
        ON activity_metrics_after_first.DimActivityId = activity_metrics_all.DimActivityId
),
thresholds AS (
    SELECT '2+ observed learners' AS Cohort, 2 AS MinLearners
    UNION ALL SELECT '10+ observed learners', 10
    UNION ALL SELECT '25+ observed learners', 25
    UNION ALL SELECT '100+ observed learners', 100
),
summary_base AS (
    SELECT
        thresholds.Cohort,
        thresholds.MinLearners,
        per_activity.*
    FROM thresholds
    INNER JOIN per_activity
        ON per_activity.ObservedLearnersThroughWindow >= thresholds.MinLearners
),
aggregate_summary AS (
    SELECT
        Cohort,
        MinLearners,
        COUNT(*) AS PJActivities,
        SUM(ObservedLearnersThroughWindow) AS ObservedLearnerActivityPairs,
        CAST(AVG(MedianDaysAfterFirst) AS decimal(12,2)) AS AvgActivityMedianDaysAfterFirst,
        CAST(AVG(P75DaysIncludingFirst) AS decimal(12,2)) AS AvgActivityP75DaysIncludingFirst,
        CAST(AVG(P80DaysIncludingFirst) AS decimal(12,2)) AS AvgActivityP80DaysIncludingFirst,
        CAST(AVG(P90DaysIncludingFirst) AS decimal(12,2)) AS AvgActivityP90DaysIncludingFirst,
        CAST(SUM(MedianDaysAfterFirst * ObservedLearnersThroughWindow) / NULLIF(SUM(ObservedLearnersThroughWindow), 0) AS decimal(12,2)) AS LearnerWeightedAvgMedianDaysAfterFirst
    FROM summary_base
    GROUP BY Cohort, MinLearners
),
median_summary AS (
    SELECT DISTINCT
        Cohort,
        CAST(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY MedianDaysAfterFirst) OVER (PARTITION BY Cohort) AS decimal(12,2)) AS MedianOfActivityMediansAfterFirst
    FROM summary_base
)
SELECT
    aggregate_summary.Cohort,
    aggregate_summary.PJActivities,
    aggregate_summary.ObservedLearnerActivityPairs,
    aggregate_summary.AvgActivityMedianDaysAfterFirst,
    median_summary.MedianOfActivityMediansAfterFirst,
    aggregate_summary.AvgActivityP75DaysIncludingFirst,
    aggregate_summary.AvgActivityP80DaysIncludingFirst,
    aggregate_summary.AvgActivityP90DaysIncludingFirst,
    aggregate_summary.LearnerWeightedAvgMedianDaysAfterFirst
FROM aggregate_summary
INNER JOIN median_summary
    ON median_summary.Cohort = aggregate_summary.Cohort
ORDER BY aggregate_summary.MinLearners;
