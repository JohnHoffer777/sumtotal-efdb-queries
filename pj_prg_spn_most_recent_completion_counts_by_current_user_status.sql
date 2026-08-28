/*
Report: PJ, PRG, and SPN Most Recent Completion Counts by Current User Status

Purpose
  Return one row per activity whose code starts with PJ, PRG, or SPN.
  A learner is counted no more than once per activity: only that learner's most
  recent completed attempt before the report run date is retained.

Current user status
  Active means the current PERSON row has Active = 1, the learner has started
  by the report run date, and the learner has not ended by that date. Every
  other matched PERSON row is counted as inactive. An unmatched count is shown
  separately so the active and inactive figures cannot silently omit bad keys.

Scope notes
  - "Prior to today" is implemented as EndDate < @ReportRunDate.
  - Both active and inactive/deleted activities are included; their current
    activity status is displayed rather than filtered out.
  - Activities with zero prior completions are included by default.
*/

DECLARE @ReportRunDate date = CONVERT(date, GETDATE());
DECLARE @ReportRunDateId int = CONVERT(int, CONVERT(char(8), @ReportRunDate, 112));
DECLARE @IncludeActivitiesWithNoPriorCompletion bit = 1;

WITH matching_activities AS (
    SELECT
        da.DimActivityId,
        a.Activity_PK,
        a.Code AS ActivityCode,
        COALESCE(NULLIF(a.ActivityName, N''), N'(Unnamed Activity)') AS ActivityName,
        CASE
            WHEN a.Active = 1 AND ISNULL(a.IsDeleted, 0) = 0 THEN N'Active'
            ELSE N'Inactive/Deleted'
        END AS CurrentActivityStatus
    FROM dbo.TBL_TMX_ACTIVITY a
    LEFT JOIN Analytics.DimActivity da
        ON da.SourceId = a.Activity_PK
    WHERE a.Code LIKE N'PJ%'
       OR a.Code LIKE N'PRG%'
       OR a.Code LIKE N'SPN%'
),
most_recent_completion AS (
    SELECT
        faa.DimActivityId,
        faa.DimEmployeeId,
        MAX(faa.EndDateId) AS MostRecentCompletionDateId
    FROM Analytics.FactActivityAttempt faa
    INNER JOIN matching_activities ma
        ON ma.DimActivityId = faa.DimActivityId
    WHERE faa.DimCompletionStatusId = 1
      AND faa.EndDateId > 0
      AND faa.EndDateId < @ReportRunDateId
      AND faa.DimEmployeeId > 0
    GROUP BY
        faa.DimActivityId,
        faa.DimEmployeeId
),
completion_with_current_user_status AS (
    SELECT
        mrc.DimActivityId,
        mrc.DimEmployeeId,
        mrc.MostRecentCompletionDateId,
        CASE
            WHEN p.PersonPK IS NULL THEN N'Unmatched Person'
            WHEN p.Active = 1
             AND p.StartDate <= @ReportRunDate
             AND (p.EndDate IS NULL OR p.EndDate > @ReportRunDate)
                THEN N'Active'
            ELSE N'Inactive'
        END AS CurrentUserStatus
    FROM most_recent_completion mrc
    LEFT JOIN Analytics.DimEmployee de
        ON de.DimEmployeeId = mrc.DimEmployeeId
    LEFT JOIN dbo.PERSON p
        ON p.PersonPK = de.SourceId
)
SELECT
    @ReportRunDate AS ReportRunDate,
    ma.Activity_PK AS ActivityId,
    ma.ActivityCode,
    ma.ActivityName,
    ma.CurrentActivityStatus,
    COUNT(c.DimEmployeeId) AS MostRecentCompletionCount,
    SUM(CASE WHEN c.CurrentUserStatus = N'Active' THEN 1 ELSE 0 END) AS CurrentlyActiveUserCompletions,
    SUM(CASE WHEN c.CurrentUserStatus = N'Inactive' THEN 1 ELSE 0 END) AS CurrentlyInactiveUserCompletions,
    SUM(CASE WHEN c.CurrentUserStatus = N'Unmatched Person' THEN 1 ELSE 0 END) AS UnmatchedPersonCompletions,
    CONVERT(date, CONVERT(char(8), MAX(c.MostRecentCompletionDateId)), 112) AS LatestIncludedCompletionDate
FROM matching_activities ma
LEFT JOIN completion_with_current_user_status c
    ON c.DimActivityId = ma.DimActivityId
GROUP BY
    ma.Activity_PK,
    ma.ActivityCode,
    ma.ActivityName,
    ma.CurrentActivityStatus
HAVING @IncludeActivitiesWithNoPriorCompletion = 1
    OR COUNT(c.DimEmployeeId) > 0
ORDER BY
    MostRecentCompletionCount DESC,
    ma.ActivityCode,
    ma.Activity_PK;
