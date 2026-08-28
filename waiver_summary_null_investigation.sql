/*
Waiver summary and NULL activity-code investigation, calendar years 2020-2025.

Metric grain: one Analytics.FactActivityAttempt row / AttemptSourceId_Big.
Waiver definition: AttendanceStatus = 'Waived'.  In the source attempt table this
maps to AttndStatusFK = 5.  Do not use WaiveInd for this tenant: the verified
waiver rows have WaiveInd = 0 and are identified by attendance status.

Category convention inferred from the emailed chart labels and the tenant's
activity-code naming convention:
  SPN% -> Client Specific
  PRG% -> Program Specific
  PJ%  -> Project Specific
  NULL/blank -> NULL
  everything else -> Non-study Specific Trainings
*/

SET NOCOUNT ON;

DECLARE @StartDate date = '2020-01-01';
DECLARE @EndDateExclusive date = '2026-01-01';

DROP TABLE IF EXISTS #Waivers;

SELECT
    f.FactActivityAttemptId,
    f.AttemptSourceId_Big,
    f.EmployeeSourceId,
    f.DimEmployeeId,
    f.ActivitySourceId,
    f.DimActivityId,
    f.EndDate AS WaiverDate,
    YEAR(f.EndDate) AS WaiverYear,
    f.CompletionStatus,
    f.AttendanceStatus,
    f.RegistrationStatus,
    a.ActivityName,
    NULLIF(LTRIM(RTRIM(a.ActivityCode)), '') AS ActivityCode,
    a.ActivityType,
    a.ActivityPrimaryDomain,
    a.Active AS DimActivityActive,
    a.IsDeleted AS DimActivityIsDeleted,
    CASE
        WHEN NULLIF(LTRIM(RTRIM(a.ActivityCode)), '') IS NULL THEN 'NULL'
        WHEN a.ActivityCode LIKE 'SPN%' THEN 'Client Specific'
        WHEN a.ActivityCode LIKE 'PRG%' THEN 'Program Specific'
        WHEN a.ActivityCode LIKE 'PJ%'  THEN 'Project Specific'
        ELSE 'Non-study Specific Trainings'
    END AS WaiverCategory
INTO #Waivers
FROM Analytics.FactActivityAttempt AS f
LEFT JOIN Analytics.DimActivity AS a
    ON a.DimActivityId = f.DimActivityId
WHERE f.AttendanceStatus = 'Waived'
  AND f.EndDate >= @StartDate
  AND f.EndDate < @EndDateExclusive;

/* Result 1: chart-ready year-by-category table. */
SELECT
    WaiverYear,
    SUM(CASE WHEN WaiverCategory = 'Client Specific' THEN 1 ELSE 0 END) AS [Client Specific],
    SUM(CASE WHEN WaiverCategory = 'Non-study Specific Trainings' THEN 1 ELSE 0 END) AS [Non-study Specific Trainings],
    SUM(CASE WHEN WaiverCategory = 'Program Specific' THEN 1 ELSE 0 END) AS [Program Specific],
    SUM(CASE WHEN WaiverCategory = 'Project Specific' THEN 1 ELSE 0 END) AS [Project Specific],
    SUM(CASE WHEN WaiverCategory = 'NULL' THEN 1 ELSE 0 END) AS [NULL],
    COUNT_BIG(*) AS [Year Total]
FROM #Waivers
GROUP BY WaiverYear
ORDER BY WaiverYear;

/* Result 2: category/grand totals and NULL percentage. */
SELECT
    WaiverCategory,
    COUNT_BIG(*) AS WaiverCount,
    COUNT(DISTINCT EmployeeSourceId) AS DistinctPeople,
    COUNT(DISTINCT ActivitySourceId) AS DistinctActivities,
    CAST(100.0 * COUNT_BIG(*) / SUM(COUNT_BIG(*)) OVER () AS decimal(9,4)) AS PercentOfAllWaivers
FROM #Waivers
GROUP BY WaiverCategory
ORDER BY WaiverCategory;

/* Result 3: current activity-master comparison by category. */
SELECT
    w.WaiverCategory,
    COUNT_BIG(*) AS Waivers,
    COUNT(DISTINCT w.ActivitySourceId) AS DistinctActivities,
    SUM(CASE WHEN a.Activity_PK IS NULL THEN 1 ELSE 0 END) AS CurrentMasterMissing,
    SUM(CASE WHEN a.Activity_PK IS NOT NULL
              AND NULLIF(LTRIM(RTRIM(a.Code)), '') IS NULL THEN 1 ELSE 0 END) AS CurrentCodeBlank,
    SUM(CASE WHEN a.Activity_PK IS NOT NULL AND a.Active = 0 THEN 1 ELSE 0 END) AS CurrentlyInactive,
    SUM(CASE WHEN a.Activity_PK IS NOT NULL AND a.IsDeleted <> 0 THEN 1 ELSE 0 END) AS CurrentlyDeleted
FROM #Waivers AS w
LEFT JOIN dbo.TBL_TMX_ACTIVITY AS a
    ON a.Activity_PK = w.ActivitySourceId
GROUP BY w.WaiverCategory
ORDER BY w.WaiverCategory;

/* Result 4: the two NULL-code activity records and their present state. */
SELECT
    w.ActivitySourceId,
    w.DimActivityId,
    w.ActivityName,
    w.ActivityCode,
    w.ActivityType,
    w.ActivityPrimaryDomain,
    COUNT_BIG(*) AS Waivers,
    COUNT(DISTINCT w.EmployeeSourceId) AS People,
    MIN(w.WaiverDate) AS FirstWaiver,
    MAX(w.WaiverDate) AS LastWaiver,
    a.Code AS CurrentActivityCode,
    a.Active AS CurrentActive,
    a.IsDeleted AS CurrentIsDeleted,
    a.CreationDt AS ActivityCreated,
    a.LstUpd AS ActivityLastUpdated,
    a.UsrName AS ActivityCreatorOrOwner
FROM #Waivers AS w
LEFT JOIN dbo.TBL_TMX_ACTIVITY AS a
    ON a.Activity_PK = w.ActivitySourceId
WHERE w.WaiverCategory = 'NULL'
GROUP BY
    w.ActivitySourceId,
    w.DimActivityId,
    w.ActivityName,
    w.ActivityCode,
    w.ActivityType,
    w.ActivityPrimaryDomain,
    a.Code,
    a.Active,
    a.IsDeleted,
    a.CreationDt,
    a.LstUpd,
    a.UsrName
ORDER BY Waivers DESC;

/* Result 5: NULL waiver reasons, updater, and batch/time concentration. */
SELECT
    w.ActivitySourceId,
    COALESCE(NULLIF(LTRIM(RTRIM(t.WaivedNotes)), ''), '[NULL/BLANK]') AS WaivedReason,
    COALESCE(NULLIF(LTRIM(RTRIM(t.UsrName)), ''), '[NULL/BLANK]') AS AttemptUpdater,
    CONVERT(date, w.WaiverDate) AS WaiverDay,
    COUNT_BIG(*) AS Waivers,
    COUNT(DISTINCT w.EmployeeSourceId) AS People,
    MIN(w.WaiverDate) AS FirstWaiverTime,
    MAX(w.WaiverDate) AS LastWaiverTime
FROM #Waivers AS w
LEFT JOIN dbo.TBL_TMX_ATTEMPT_REPLICATION AS t
    ON t.Attempt_PK = w.AttemptSourceId_Big
WHERE w.WaiverCategory = 'NULL'
GROUP BY
    w.ActivitySourceId,
    COALESCE(NULLIF(LTRIM(RTRIM(t.WaivedNotes)), ''), '[NULL/BLANK]'),
    COALESCE(NULLIF(LTRIM(RTRIM(t.UsrName)), ''), '[NULL/BLANK]'),
    CONVERT(date, w.WaiverDate)
ORDER BY Waivers DESC;

/* Result 6: organizational and geographic concentration of NULL rows.
   PersonOptional1 fields follow the locally documented tenant mapping. */
SELECT
    COALESCE(de.RoleName, '[NULL/BLANK]') AS LearningRole,
    COALESCE(de.Title, '[NULL/BLANK]') AS JobTitle,
    COALESCE(de.Country, '[NULL/BLANK]') AS Country,
    COALESCE(de.City, '[NULL/BLANK]') AS CityOrSite,
    COALESCE(po.Text1, '[NULL/BLANK]') AS OracleDepartment,
    COALESCE(po.Text5, '[NULL/BLANK]') AS LineOfBusiness,
    COALESCE(po.Text6, '[NULL/BLANK]') AS Division,
    COALESCE(po.Text7, '[NULL/BLANK]') AS DepartmentGroup,
    COALESCE(po.Text8, '[NULL/BLANK]') AS ModifiedDepartment,
    COALESCE(po.Text9, '[NULL/BLANK]') AS SubDepartment,
    COALESCE(po.Text11, '[NULL/BLANK]') AS Region,
    COUNT_BIG(*) AS Waivers,
    COUNT(DISTINCT w.EmployeeSourceId) AS People
FROM #Waivers AS w
LEFT JOIN Analytics.DimEmployee AS de
    ON de.DimEmployeeID = w.DimEmployeeId
LEFT JOIN dbo.PersonOptional1 AS po
    ON po.PersonFK = w.EmployeeSourceId
WHERE w.WaiverCategory = 'NULL'
GROUP BY
    de.RoleName,
    de.Title,
    de.Country,
    de.City,
    po.Text1,
    po.Text5,
    po.Text6,
    po.Text7,
    po.Text8,
    po.Text9,
    po.Text11
ORDER BY Waivers DESC;

/* Result 7: approval fields. All 55 were NULL at the 2026-07-31 snapshot. */
SELECT
    f.RegistrationApprovalStatus,
    f.RegistrationApprovalEmployeeSourceId,
    f.TrainingApprovalStatus,
    f.TrainingApprovalEmployeeSourceId,
    f.TrackApprovalStatus,
    f.TrackApprovalEmployeeSourceId,
    f.AdvanceLevel1ApprovalStatus,
    f.AdvanceLevel1ApprovalEmployeeSourceId,
    f.AdvanceLevel2ApprovalStatus,
    f.AdvanceLevel2ApprovalEmployeeSourceId,
    COUNT_BIG(*) AS Waivers
FROM #Waivers AS w
INNER JOIN Analytics.FactActivityAttempt AS f
    ON f.FactActivityAttemptId = w.FactActivityAttemptId
WHERE w.WaiverCategory = 'NULL'
GROUP BY
    f.RegistrationApprovalStatus,
    f.RegistrationApprovalEmployeeSourceId,
    f.TrainingApprovalStatus,
    f.TrainingApprovalEmployeeSourceId,
    f.TrackApprovalStatus,
    f.TrackApprovalEmployeeSourceId,
    f.AdvanceLevel1ApprovalStatus,
    f.AdvanceLevel1ApprovalEmployeeSourceId,
    f.AdvanceLevel2ApprovalStatus,
    f.AdvanceLevel2ApprovalEmployeeSourceId;

/* Result 8: attempt status-history transitions for the NULL rows. */
SELECT
    c.LOGACTION,
    c.LOGACTIONBY,
    c.WaiveInd,
    c.CompletionStatus,
    c.AttndStatusFK,
    c.CurrentAttemptInd,
    COALESCE(NULLIF(LTRIM(RTRIM(c.WaivedNotes)), ''), '[NULL/BLANK]') AS WaivedNotes,
    COUNT_BIG(*) AS AuditVersions,
    COUNT(DISTINCT c.Attempt_PK) AS Attempts,
    MIN(c.LOGACTIONTM) AS FirstAudit,
    MAX(c.LOGACTIONTM) AS LastAudit
FROM #Waivers AS w
INNER JOIN dbo.CFR_TMX_ATTEMPT_REPLICATION AS c WITH (NOLOCK)
    ON c.Attempt_PK = w.AttemptSourceId_Big
WHERE w.WaiverCategory = 'NULL'
GROUP BY
    c.LOGACTION,
    c.LOGACTIONBY,
    c.WaiveInd,
    c.CompletionStatus,
    c.AttndStatusFK,
    c.CurrentAttemptInd,
    COALESCE(NULLIF(LTRIM(RTRIM(c.WaivedNotes)), ''), '[NULL/BLANK]')
ORDER BY FirstAudit;

/* Result 9: activity audit proves whether the code ever existed and activity
   state at each change.  Both NULL activities were created with Code = NULL,
   were active at waiver time, and were made inactive (not deleted) 2024-04-01. */
SELECT
    c.Activity_PK,
    c.LOGACTION,
    c.LOGACTIONBY,
    c.LOGACTIONTM,
    c.TxnID,
    c.ActivityName,
    c.Code,
    c.Active,
    c.IsDeleted,
    c.CreationDt,
    c.LstUpd,
    c.UsrName
FROM dbo.CFR_TMX_ACTIVITY AS c WITH (NOLOCK)
WHERE c.Activity_PK IN (
    SELECT DISTINCT ActivitySourceId
    FROM #Waivers
    WHERE WaiverCategory = 'NULL'
)
ORDER BY c.Activity_PK, c.LOGACTIONTM, c.Tbl_Pk;
