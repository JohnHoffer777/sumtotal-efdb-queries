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
)
SELECT
    activity_metrics_all.ActivityCode,
    activity_metrics_all.ActivityName,
    activity_metrics_all.FirstActivityStart,
    activity_metrics_all.DistinctLearnersEver,
    activity_metrics_all.ObservedLearnersThroughWindow,
    ISNULL(activity_metrics_after_first.OtherLearnersThroughWindow, 0) AS OtherLearnersThroughWindow,
    CAST(activity_metrics_after_first.MedianDaysAfterFirst AS decimal(12,2)) AS MedianDaysAfterFirst,
    CAST(activity_metrics_after_first.P75DaysAfterFirst AS decimal(12,2)) AS P75DaysAfterFirst,
    CAST(activity_metrics_after_first.P90DaysAfterFirst AS decimal(12,2)) AS P90DaysAfterFirst,
    CAST(activity_metrics_all.MedianDaysIncludingFirst AS decimal(12,2)) AS MedianDaysIncludingFirst,
    CAST(activity_metrics_all.P75DaysIncludingFirst AS decimal(12,2)) AS P75DaysIncludingFirst,
    CAST(activity_metrics_all.P80DaysIncludingFirst AS decimal(12,2)) AS P80DaysIncludingFirst,
    CAST(activity_metrics_all.P90DaysIncludingFirst AS decimal(12,2)) AS P90DaysIncludingFirst,
    CAST(activity_metrics_all.MaxDaysIncludingFirst AS decimal(12,2)) AS MaxDaysIncludingFirst
FROM activity_metrics_all
LEFT JOIN activity_metrics_after_first
    ON activity_metrics_after_first.DimActivityId = activity_metrics_all.DimActivityId
ORDER BY activity_metrics_all.ObservedLearnersThroughWindow DESC, activity_metrics_all.ActivityCode;
