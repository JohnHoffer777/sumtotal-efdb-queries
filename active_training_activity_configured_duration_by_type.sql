/*
Configured duration summary by active activity type.
*/

SELECT
    da.ActivityType,
    COUNT(*) AS ActiveActivities,
    SUM(CASE WHEN da.EstimatedDurationInHours IS NOT NULL THEN 1 ELSE 0 END) AS ActivitiesWithEstimatedDuration,
    SUM(CASE WHEN da.EstimatedDurationInHours > 0 THEN 1 ELSE 0 END) AS ActivitiesWithPositiveEstimatedDuration,
    MAX(da.EstimatedDurationInHours) AS MaxConfiguredEstimatedDurationInHours,
    CAST(MAX(da.EstimatedDurationInHours) / 8.0 AS decimal(18,2)) AS MaxConfiguredEstimatedDurationGuiTrainingDays8h,
    CAST(MAX(da.EstimatedDurationInHours) / 24.0 AS decimal(18,2)) AS MaxConfiguredEstimatedDuration24HourDays,
    SUM(CASE WHEN da.EstimatedDurationInHours >= 24 THEN 1 ELSE 0 END) AS ActivitiesAtLeast24ConfiguredHours,
    SUM(CASE WHEN da.EstimatedDurationInHours >= 100 THEN 1 ELSE 0 END) AS ActivitiesAtLeast100ConfiguredHours
FROM Analytics.DimActivity da
LEFT JOIN dbo.TBL_TMX_ACTIVITY ta
    ON ta.Activity_PK = da.SourceId
WHERE ISNULL(ta.Active, da.Active) = 1
  AND ISNULL(ISNULL(ta.IsDeleted, da.IsDeleted), 0) = 0
GROUP BY
    da.ActivityType
ORDER BY
    MaxConfiguredEstimatedDurationInHours DESC,
    da.ActivityType;
