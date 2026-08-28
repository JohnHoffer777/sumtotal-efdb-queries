DECLARE @WindowStart datetime = CAST('2025-06-15T00:00:00' AS datetime);
DECLARE @WindowEnd datetime = CAST('2026-06-15T00:00:00' AS datetime);

WITH pj_activities AS (
    SELECT DISTINCT
        da.DimActivityId,
        COALESCE(NULLIF(da.ActivityCode, ''), NULLIF(ta.Code, '')) AS ActivityCode,
        COALESCE(NULLIF(da.ActivityName, ''), NULLIF(ta.ActivityName, ''), '(Unnamed Activity)') AS ActivityName,
        CAST(ta.CreationDt AS datetime) AS ActivityCreateDate
    FROM Analytics.DimActivity da
    INNER JOIN dbo.TBL_TMX_ACTIVITY ta
        ON ta.Activity_PK = da.SourceID
    WHERE COALESCE(NULLIF(da.ActivityCode, ''), NULLIF(ta.Code, '')) LIKE 'PJ%'
      AND ta.CreationDt IS NOT NULL
      AND ta.CreationDt >= @WindowStart
      AND ta.CreationDt < @WindowEnd
),
learner_first_completion AS (
    SELECT
        pa.DimActivityId,
        pa.ActivityCode,
        pa.ActivityName,
        pa.ActivityCreateDate,
        COALESCE(
            CAST(faa.EmployeeSourceId AS varchar(64)),
            CAST(de.SourceId AS varchar(64)),
            CAST(faa.DimEmployeeId AS varchar(64))
        ) AS LearnerId,
        MIN(CAST(faa.EndDate AS datetime)) AS FirstLearnerCompletion
    FROM pj_activities pa
    INNER JOIN Analytics.FactActivityAttempt faa
        ON faa.DimActivityId = pa.DimActivityId
    LEFT JOIN Analytics.DimEmployee de
        ON de.DimEmployeeID = faa.DimEmployeeId
    WHERE faa.EndDate IS NOT NULL
      AND (faa.CompletionStatus = 'Completed' OR faa.CompletionStatusValue = 1)
      AND faa.EndDate >= pa.ActivityCreateDate
      AND faa.EndDate < @WindowEnd
      AND COALESCE(
            CAST(faa.EmployeeSourceId AS varchar(64)),
            CAST(de.SourceId AS varchar(64)),
            CAST(faa.DimEmployeeId AS varchar(64))
          ) IS NOT NULL
    GROUP BY
        pa.DimActivityId,
        pa.ActivityCode,
        pa.ActivityName,
        pa.ActivityCreateDate,
        COALESCE(
            CAST(faa.EmployeeSourceId AS varchar(64)),
            CAST(de.SourceId AS varchar(64)),
            CAST(faa.DimEmployeeId AS varchar(64))
        )
),
offsets_all AS (
    SELECT
        DimActivityId,
        ActivityCode,
        ActivityName,
        ActivityCreateDate,
        DATEDIFF(SECOND, ActivityCreateDate, FirstLearnerCompletion) / 86400.0 AS DaysAfterCreateDate
    FROM learner_first_completion
),
activity_metrics AS (
    SELECT DISTINCT
        pj_activities.DimActivityId,
        pj_activities.ActivityCode,
        pj_activities.ActivityName,
        pj_activities.ActivityCreateDate,
        COUNT(offsets_all.DaysAfterCreateDate) OVER (PARTITION BY pj_activities.DimActivityId) AS ObservedCompletersThroughWindow,
        PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY offsets_all.DaysAfterCreateDate) OVER (PARTITION BY pj_activities.DimActivityId) AS MedianDaysAfterCreateDate,
        PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY offsets_all.DaysAfterCreateDate) OVER (PARTITION BY pj_activities.DimActivityId) AS P75DaysAfterCreateDate,
        PERCENTILE_CONT(0.80) WITHIN GROUP (ORDER BY offsets_all.DaysAfterCreateDate) OVER (PARTITION BY pj_activities.DimActivityId) AS P80DaysAfterCreateDate,
        PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY offsets_all.DaysAfterCreateDate) OVER (PARTITION BY pj_activities.DimActivityId) AS P90DaysAfterCreateDate,
        MAX(offsets_all.DaysAfterCreateDate) OVER (PARTITION BY pj_activities.DimActivityId) AS MaxDaysAfterCreateDate
    FROM pj_activities
    INNER JOIN offsets_all
        ON offsets_all.DimActivityId = pj_activities.DimActivityId
)
SELECT
    ActivityCode,
    ActivityName,
    ActivityCreateDate,
    ObservedCompletersThroughWindow,
    CAST(MedianDaysAfterCreateDate AS decimal(12,2)) AS MedianDaysAfterCreateDate,
    CAST(P75DaysAfterCreateDate AS decimal(12,2)) AS P75DaysAfterCreateDate,
    CAST(P80DaysAfterCreateDate AS decimal(12,2)) AS P80DaysAfterCreateDate,
    CAST(P90DaysAfterCreateDate AS decimal(12,2)) AS P90DaysAfterCreateDate,
    CAST(MaxDaysAfterCreateDate AS decimal(12,2)) AS MaxDaysAfterCreateDate
FROM activity_metrics
WHERE ObservedCompletersThroughWindow >= 2
ORDER BY ObservedCompletersThroughWindow DESC, ActivityCode;
