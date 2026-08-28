/*
Longest configured duration for active, non-deleted training activities.

TBL_TMX_ACTIVITY.EstDur is stored in seconds.
Analytics.DimActivity.EstimatedDurationInHours exposes the same value in hours.

The SumTotal GUI duration editor appears to render the Day(s) field as
8-hour training days, not 24-hour calendar days. For example:
  2,592,000 seconds = 720 hours = 90 GUI training days = 30 calendar days.
*/

SELECT TOP 100
    da.DimActivityId,
    da.SourceId AS ActivitySourceId,
    COALESCE(da.ActivityCode, ta.Code) AS ActivityCode,
    COALESCE(da.ActivityName, ta.ActivityName) AS ActivityName,
    da.ActivityType,
    da.ActivityLabel,
    da.EstimatedDuration AS EstimatedDurationSeconds,
    da.EstimatedDurationInHours,
    CAST(da.EstimatedDurationInHours / 8.0 AS decimal(18,2)) AS EstimatedDurationGuiTrainingDays8h,
    CAST(da.EstimatedDurationInHours / 24.0 AS decimal(18,2)) AS EstimatedDuration24HourDays,
    CONVERT(bigint, ROUND(da.EstimatedDuration, 0)) / 28800 AS EstimatedDurationGuiDayPart,
    (CONVERT(bigint, ROUND(da.EstimatedDuration, 0)) % 28800) / 3600 AS EstimatedDurationGuiHourPart,
    (CONVERT(bigint, ROUND(da.EstimatedDuration, 0)) % 3600) / 60 AS EstimatedDurationGuiMinutePart,
    CONVERT(bigint, ROUND(da.EstimatedDuration, 0)) % 60 AS EstimatedDurationGuiSecondPart,
    da.EstimatedCreditHours,
    ta.EstDur AS RawActivityEstDurSeconds,
    ta.EstCrdHrs AS RawActivityEstCreditHours,
    ISNULL(ta.Active, da.Active) AS Active,
    ISNULL(ISNULL(ta.IsDeleted, da.IsDeleted), 0) AS IsDeleted,
    COALESCE(da.CreationDate, ta.CreationDt) AS ActivityCreateDate,
    COALESCE(da.LastUpdated, ta.LstUpd) AS ActivityLastUpdated
FROM Analytics.DimActivity da
LEFT JOIN dbo.TBL_TMX_ACTIVITY ta
    ON ta.Activity_PK = da.SourceId
WHERE ISNULL(ta.Active, da.Active) = 1
  AND ISNULL(ISNULL(ta.IsDeleted, da.IsDeleted), 0) = 0
  AND da.EstimatedDurationInHours IS NOT NULL
  AND da.EstimatedDurationInHours > 0
ORDER BY
    da.EstimatedDurationInHours DESC,
    ActivityCode;
