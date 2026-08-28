/*
Observed elapsed duration extremes from Analytics.FactActivityAttempt.

This is intentionally an anomaly check. ElapsedSecondsInHours can be much
larger than the wall-clock distance between StartDate and EndDate, and users
can start training then walk away. Use configured duration for official
"longest training" answers.
*/

WITH absolute_max AS (
    SELECT
        MAX(ElapsedSecondsInHours) AS MaxElapsedSecondsInHours
    FROM Analytics.FactActivityAttempt
    WHERE ElapsedSecondsInHours IS NOT NULL
),
active_max AS (
    SELECT
        MAX(faa.ElapsedSecondsInHours) AS MaxElapsedSecondsInHours
    FROM Analytics.FactActivityAttempt faa
    INNER JOIN Analytics.DimActivity da
        ON da.DimActivityId = faa.DimActivityId
    LEFT JOIN dbo.TBL_TMX_ACTIVITY ta
        ON ta.Activity_PK = da.SourceId
    WHERE faa.ElapsedSecondsInHours IS NOT NULL
      AND ISNULL(ta.Active, da.Active) = 1
      AND ISNULL(ISNULL(ta.IsDeleted, da.IsDeleted), 0) = 0
),
attempt_extremes AS (
    SELECT
        'Absolute max observed attempt, any activity current status' AS ExtremeType,
        faa.FactActivityAttemptId,
        faa.AttemptSourceId,
        faa.RegistrationSourceId,
        faa.EmployeeSourceId,
        da.SourceId AS ActivitySourceId,
        da.ActivityCode,
        da.ActivityName,
        da.ActivityType,
        da.EstimatedDurationInHours AS ConfiguredEstimatedDurationInHours,
        ISNULL(ta.Active, da.Active) AS ActivityActive,
        ISNULL(ISNULL(ta.IsDeleted, da.IsDeleted), 0) AS ActivityIsDeleted,
        faa.ElapsedSeconds,
        faa.ElapsedSecondsInHours,
        CAST(faa.ElapsedSecondsInHours / 24.0 AS decimal(38,2)) AS ElapsedDays,
        faa.StartDate,
        faa.EndDate,
        DATEDIFF(hour, faa.StartDate, faa.EndDate) AS WallClockHoursFromStartToEnd,
        faa.CompletionStatus,
        faa.CompletionStatusValue,
        faa.RegistrationStatus,
        faa.RegistrationStatusValue
    FROM Analytics.FactActivityAttempt faa
    CROSS JOIN absolute_max am
    LEFT JOIN Analytics.DimActivity da
        ON da.DimActivityId = faa.DimActivityId
    LEFT JOIN dbo.TBL_TMX_ACTIVITY ta
        ON ta.Activity_PK = da.SourceId
    WHERE faa.ElapsedSecondsInHours = am.MaxElapsedSecondsInHours

    UNION ALL

    SELECT
        'Max observed attempt on currently active/non-deleted activity' AS ExtremeType,
        faa.FactActivityAttemptId,
        faa.AttemptSourceId,
        faa.RegistrationSourceId,
        faa.EmployeeSourceId,
        da.SourceId AS ActivitySourceId,
        da.ActivityCode,
        da.ActivityName,
        da.ActivityType,
        da.EstimatedDurationInHours AS ConfiguredEstimatedDurationInHours,
        ISNULL(ta.Active, da.Active) AS ActivityActive,
        ISNULL(ISNULL(ta.IsDeleted, da.IsDeleted), 0) AS ActivityIsDeleted,
        faa.ElapsedSeconds,
        faa.ElapsedSecondsInHours,
        CAST(faa.ElapsedSecondsInHours / 24.0 AS decimal(38,2)) AS ElapsedDays,
        faa.StartDate,
        faa.EndDate,
        DATEDIFF(hour, faa.StartDate, faa.EndDate) AS WallClockHoursFromStartToEnd,
        faa.CompletionStatus,
        faa.CompletionStatusValue,
        faa.RegistrationStatus,
        faa.RegistrationStatusValue
    FROM Analytics.FactActivityAttempt faa
    CROSS JOIN active_max am
    INNER JOIN Analytics.DimActivity da
        ON da.DimActivityId = faa.DimActivityId
    LEFT JOIN dbo.TBL_TMX_ACTIVITY ta
        ON ta.Activity_PK = da.SourceId
    WHERE faa.ElapsedSecondsInHours = am.MaxElapsedSecondsInHours
      AND ISNULL(ta.Active, da.Active) = 1
      AND ISNULL(ISNULL(ta.IsDeleted, da.IsDeleted), 0) = 0
)
SELECT *
FROM attempt_extremes
ORDER BY
    CASE
        WHEN ExtremeType LIKE 'Max observed attempt on currently active%' THEN 1
        ELSE 2
    END;
