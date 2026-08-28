/*
Waiver summary and NULL-code investigation, 2020-2025.

Primary grain: one dbo.TBL_TMX_ATTEMPT_REPLICATION row (Attempt_PK).
Waiver = AttndStatusFK 5. WaiveInd is not the waiver flag in this tenant.

Raw chart categories use the attempted activity's own Code:
  SPN% Client Specific; PRG% Program Specific; PJ% Project Specific;
  NULL/blank NULL; everything else Non-study Specific Trainings.

RecoveredCategory falls back to parent/reference codes and is the diagnostic
view, not the raw chart view.
*/
SET NOCOUNT ON;
DECLARE @StartDate date = '2020-01-01';
DECLARE @EndDateExclusive date = '2026-01-01';
DROP TABLE IF EXISTS #Waivers;

SELECT
    t.Attempt_PK,
    t.EmpFK,
    t.ActivityFK,
    t.RootAttemptFK,
    t.EndDt AS WaiverDate,
    YEAR(t.EndDt) AS WaiverYear,
    t.WaivedNotes,
    t.UsrName AS AttemptUpdater,
    a.ActivityName,
    NULLIF(LTRIM(RTRIM(a.Code)), '') AS ActivityCode,
    a.Active AS ActivityActive,
    a.IsDeleted AS ActivityIsDeleted,
    a.PrntActFK,
    a.ReferenceActFK,
    NULLIF(LTRIM(RTRIM(pa.Code)), '') AS ParentActivityCode,
    pa.ActivityName AS ParentActivityName,
    NULLIF(LTRIM(RTRIM(ra.Code)), '') AS ReferenceActivityCode,
    COALESCE(NULLIF(LTRIM(RTRIM(a.Code)), ''),
             NULLIF(LTRIM(RTRIM(pa.Code)), ''),
             NULLIF(LTRIM(RTRIM(ra.Code)), '')) AS EffectiveActivityCode,
    CASE
        WHEN NULLIF(LTRIM(RTRIM(a.Code)), '') IS NULL THEN 'NULL'
        WHEN a.Code LIKE 'SPN%' THEN 'Client Specific'
        WHEN a.Code LIKE 'PRG%' THEN 'Program Specific'
        WHEN a.Code LIKE 'PJ%' THEN 'Project Specific'
        ELSE 'Non-study Specific Trainings'
    END AS RawCategory,
    CASE
        WHEN COALESCE(NULLIF(LTRIM(RTRIM(a.Code)), ''),
                      NULLIF(LTRIM(RTRIM(pa.Code)), ''),
                      NULLIF(LTRIM(RTRIM(ra.Code)), '')) IS NULL THEN 'NULL'
        WHEN COALESCE(NULLIF(LTRIM(RTRIM(a.Code)), ''),
                      NULLIF(LTRIM(RTRIM(pa.Code)), ''),
                      NULLIF(LTRIM(RTRIM(ra.Code)), '')) LIKE 'SPN%' THEN 'Client Specific'
        WHEN COALESCE(NULLIF(LTRIM(RTRIM(a.Code)), ''),
                      NULLIF(LTRIM(RTRIM(pa.Code)), ''),
                      NULLIF(LTRIM(RTRIM(ra.Code)), '')) LIKE 'PRG%' THEN 'Program Specific'
        WHEN COALESCE(NULLIF(LTRIM(RTRIM(a.Code)), ''),
                      NULLIF(LTRIM(RTRIM(pa.Code)), ''),
                      NULLIF(LTRIM(RTRIM(ra.Code)), '')) LIKE 'PJ%' THEN 'Project Specific'
        ELSE 'Non-study Specific Trainings'
    END AS RecoveredCategory
INTO #Waivers
FROM dbo.TBL_TMX_ATTEMPT_REPLICATION t WITH (NOLOCK)
INNER JOIN dbo.TBL_TMX_ACTIVITY a WITH (NOLOCK)
    ON a.Activity_PK = t.ActivityFK
LEFT JOIN dbo.TBL_TMX_ACTIVITY pa WITH (NOLOCK)
    ON pa.Activity_PK = a.PrntActFK
LEFT JOIN dbo.TBL_TMX_ACTIVITY ra WITH (NOLOCK)
    ON ra.Activity_PK = a.ReferenceActFK
WHERE t.AttndStatusFK = 5
  AND t.EndDt >= @StartDate
  AND t.EndDt < @EndDateExclusive;

/* 1. Raw/chart-compatible year table. */
SELECT WaiverYear,
 SUM(CASE WHEN RawCategory='Client Specific' THEN 1 ELSE 0 END) [Client Specific],
 SUM(CASE WHEN RawCategory='Non-study Specific Trainings' THEN 1 ELSE 0 END) [Non-study Specific Trainings],
 SUM(CASE WHEN RawCategory='Program Specific' THEN 1 ELSE 0 END) [Program Specific],
 SUM(CASE WHEN RawCategory='Project Specific' THEN 1 ELSE 0 END) [Project Specific],
 SUM(CASE WHEN RawCategory='NULL' THEN 1 ELSE 0 END) [NULL],
 COUNT_BIG(*) [Year Total]
FROM #Waivers GROUP BY WaiverYear ORDER BY WaiverYear;

/* 2. Raw totals and percentages. */
SELECT RawCategory WaiverCategory,
 COUNT_BIG(*) WaiverCount,
 COUNT(DISTINCT EmpFK) DistinctPeople,
 COUNT(DISTINCT ActivityFK) DistinctActivities,
 CAST(100.0*COUNT_BIG(*)/SUM(COUNT_BIG(*)) OVER() AS decimal(9,4)) PercentOfAllWaivers
FROM #Waivers GROUP BY RawCategory ORDER BY RawCategory;

/* 3. Corrected table using own -> parent -> reference code. */
SELECT WaiverYear,
 SUM(CASE WHEN RecoveredCategory='Client Specific' THEN 1 ELSE 0 END) [Client Specific],
 SUM(CASE WHEN RecoveredCategory='Non-study Specific Trainings' THEN 1 ELSE 0 END) [Non-study Specific Trainings],
 SUM(CASE WHEN RecoveredCategory='Program Specific' THEN 1 ELSE 0 END) [Program Specific],
 SUM(CASE WHEN RecoveredCategory='Project Specific' THEN 1 ELSE 0 END) [Project Specific],
 SUM(CASE WHEN RecoveredCategory='NULL' THEN 1 ELSE 0 END) [NULL],
 COUNT_BIG(*) [Year Total]
FROM #Waivers GROUP BY WaiverYear ORDER BY WaiverYear;

/* 4. Raw NULL mechanism. */
SELECT
 CASE WHEN PrntActFK IS NOT NULL AND ParentActivityCode IS NOT NULL
      THEN 'Code-less bundled child; parent code available'
      ELSE 'Standalone activity; no own/parent/reference code' END NullMechanism,
 COUNT_BIG(*) Waivers,
 COUNT(DISTINCT EmpFK) People,
 COUNT(DISTINCT ActivityFK) Activities,
 MIN(WaiverDate) FirstWaiver,
 MAX(WaiverDate) LastWaiver,
 SUM(CASE WHEN ActivityActive=1 THEN 1 ELSE 0 END) CurrentlyActive,
 SUM(CASE WHEN ActivityIsDeleted<>0 THEN 1 ELSE 0 END) CurrentlyDeleted,
 SUM(CASE WHEN NULLIF(LTRIM(RTRIM(WaivedNotes)),'') IS NULL THEN 1 ELSE 0 END) NoWaiverNote
FROM #Waivers WHERE RawCategory='NULL'
GROUP BY CASE WHEN PrntActFK IS NOT NULL AND ParentActivityCode IS NOT NULL
              THEN 'Code-less bundled child; parent code available'
              ELSE 'Standalone activity; no own/parent/reference code' END
ORDER BY Waivers DESC;

/* 5. Recovered destination of raw NULL. */
SELECT RecoveredCategory,
 COUNT_BIG(*) Waivers,
 COUNT(DISTINCT EmpFK) People,
 COUNT(DISTINCT ActivityFK) Activities,
 CAST(100.0*COUNT_BIG(*)/SUM(COUNT_BIG(*)) OVER() AS decimal(9,4)) PercentOfRawNull
FROM #Waivers WHERE RawCategory='NULL'
GROUP BY RecoveredCategory ORDER BY Waivers DESC;

/* 6. Top NULL activity/title clusters. */
SELECT TOP (50) ActivityFK,ActivityName,ParentActivityCode,ParentActivityName,
 ReferenceActivityCode,COUNT_BIG(*) Waivers,COUNT(DISTINCT EmpFK) People,
 MIN(WaiverDate) FirstWaiver,MAX(WaiverDate) LastWaiver,
 MAX(AttemptUpdater) ExampleUpdater
FROM #Waivers WHERE RawCategory='NULL'
GROUP BY ActivityFK,ActivityName,ParentActivityCode,ParentActivityName,ReferenceActivityCode
ORDER BY Waivers DESC,ActivityFK;

/* 7. Evidence that many code-less child waivers are cascade/root records. */
SELECT
 CASE WHEN w.RootAttemptFK IS NULL THEN 'RootAttemptFK NULL'
      WHEN rt.Attempt_PK IS NULL THEN 'Root attempt row missing'
      WHEN rt.AttndStatusFK=5 THEN 'Root attempt waived'
      ELSE 'Root attempt other status' END RootAttemptOutcome,
 COUNT_BIG(*) ChildWaivers,
 COUNT(DISTINCT w.EmpFK) People,
 COUNT(DISTINCT w.ActivityFK) ChildActivities,
 COUNT(DISTINCT rt.Attempt_PK) RootAttempts,
 SUM(CASE WHEN rt.EndDt=w.WaiverDate THEN 1 ELSE 0 END) ExactSameEndTime,
 SUM(CASE WHEN ABS(DATEDIFF(minute,rt.EndDt,w.WaiverDate))<=5 THEN 1 ELSE 0 END) WithinFiveMinutes
FROM #Waivers w
LEFT JOIN dbo.TBL_TMX_ATTEMPT_REPLICATION rt WITH (NOLOCK)
 ON rt.Attempt_PK=w.RootAttemptFK
WHERE w.RawCategory='NULL' AND w.PrntActFK IS NOT NULL
GROUP BY CASE WHEN w.RootAttemptFK IS NULL THEN 'RootAttemptFK NULL'
              WHEN rt.Attempt_PK IS NULL THEN 'Root attempt row missing'
              WHEN rt.AttndStatusFK=5 THEN 'Root attempt waived'
              ELSE 'Root attempt other status' END
ORDER BY ChildWaivers DESC;

/* 8. The only 55 genuinely unresolved standalone rows. */
SELECT ActivityFK,ActivityName,COUNT_BIG(*) Waivers,COUNT(DISTINCT EmpFK) People,
 MIN(WaiverDate) FirstWaiver,MAX(WaiverDate) LastWaiver,
 COALESCE(NULLIF(LTRIM(RTRIM(WaivedNotes)),''),'[NULL/BLANK]') WaivedReason,
 AttemptUpdater,MAX(ActivityActive) CurrentActive,MAX(ActivityIsDeleted) CurrentIsDeleted
FROM #Waivers
WHERE RawCategory='NULL' AND EffectiveActivityCode IS NULL
GROUP BY ActivityFK,ActivityName,
 COALESCE(NULLIF(LTRIM(RTRIM(WaivedNotes)),''),'[NULL/BLANK]'),AttemptUpdater
ORDER BY Waivers DESC;

/* Optional audit proof for the two unresolved activities. */
SELECT c.Activity_PK,c.LOGACTION,c.LOGACTIONBY,c.LOGACTIONTM,c.ActivityName,
 c.Code,c.Active,c.IsDeleted,c.CreationDt,c.LstUpd,c.UsrName
FROM dbo.CFR_TMX_ACTIVITY c WITH (NOLOCK)
WHERE c.Activity_PK IN
 (SELECT DISTINCT ActivityFK FROM #Waivers
  WHERE RawCategory='NULL' AND EffectiveActivityCode IS NULL)
ORDER BY c.Activity_PK,c.LOGACTIONTM,c.Tbl_Pk;
