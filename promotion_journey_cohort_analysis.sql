/*
Purpose
  Reproducible 25-person promotion-journey and early-training analysis.

Operational definitions
  - Current employee: PERSON.Active = 1, PERSON.Deleted = 0, and no EndDate before @AsOfDate.
  - 5+ years of tenure: StartDate is on or before the date five years before @AsOfDate.
  - Initial job: earliest CFR_PERSONRELATION INS row.
  - Valid full-history proxy: first INS audit is within @HireAuditToleranceDays of StartDate.
  - Promotion proxy: an UPD row where JobTitle changes from the preceding audited state.
    This is a title-change proxy, not proof of compensation or grade advancement.
  - Early training: distinct activities completed in the first @EarlyTrainingDays after StartDate
    and before the first title change.
  - Faster/slower: sample tertiles ranked by days from StartDate to first title change.

Randomization
  The sample is deterministic and reproducible using SHA2_256 over @RandomSeed + PersonPK.
*/

SET NOCOUNT ON;

DECLARE @AsOfDate date = '2026-08-27';
DECLARE @InitialJobTitle nvarchar(255) = N'Assist Scientist';
DECLARE @HireStartDate date = '2019-01-01';
DECLARE @HireEndDateExclusive date = '2020-01-01';
DECLARE @InitialLocationCode nvarchar(100) = N'USVARICHM1';
DECLARE @SampleSize int = 25;
DECLARE @HireAuditToleranceDays int = 45;
DECLARE @EarlyTrainingDays int = 180;
DECLARE @RandomSeed nvarchar(100) = N'promotion-cohort-20260827-';

IF OBJECT_ID('tempdb..#EligiblePool') IS NOT NULL DROP TABLE #EligiblePool;
IF OBJECT_ID('tempdb..#Cohort') IS NOT NULL DROP TABLE #Cohort;
IF OBJECT_ID('tempdb..#AuditOrdered') IS NOT NULL DROP TABLE #AuditOrdered;
IF OBJECT_ID('tempdb..#TitleChanges') IS NOT NULL DROP TABLE #TitleChanges;
IF OBJECT_ID('tempdb..#CohortSummary') IS NOT NULL DROP TABLE #CohortSummary;
IF OBJECT_ID('tempdb..#TrainingGroups') IS NOT NULL DROP TABLE #TrainingGroups;
IF OBJECT_ID('tempdb..#Training180') IS NOT NULL DROP TABLE #Training180;

WITH CurrentEmployees AS (
    SELECT
        p.PersonPK,
        p.PersonNumber,
        COALESCE(NULLIF(p.FullName, N''), CONCAT(p.LastName, N', ', p.FirstName)) AS EmployeeName,
        p.StartDate,
        p.EndDate,
        pr.JobTitle AS CurrentJobTitle,
        pr.JobNumber AS CurrentJobNumber,
        pr.LocationCode,
        pr.LocationName,
        de.Email,
        de.Country,
        po.Text3 AS Division,
        po.Text5 AS Department
    FROM dbo.PERSON p
    INNER JOIN dbo.PERSONRELATION pr
        ON pr.PersonFK = p.PersonPK
    LEFT JOIN dbo.PERSONOPTIONAL1 po
        ON po.PersonFK = p.PersonPK
    OUTER APPLY (
        SELECT TOP (1)
            d.Email,
            d.Country
        FROM Analytics.DimEmployee d
        WHERE d.SourceId = p.PersonPK
        ORDER BY d.IsActive DESC, d.IsDeleted ASC, d.DimEmployeeID DESC
    ) de
    WHERE p.Active = 1
      AND p.Deleted = 0
      AND p.StartDate IS NOT NULL
      AND CAST(p.StartDate AS date) <= DATEADD(year, -5, @AsOfDate)
      AND p.StartDate >= @HireStartDate
      AND p.StartDate < @HireEndDateExclusive
      AND (p.EndDate IS NULL OR CAST(p.EndDate AS date) >= @AsOfDate)
),
FirstInsRanked AS (
    SELECT
        e.*,
        c.JobTitle AS InitialJobTitle,
        c.JobNumber AS InitialJobNumber,
        c.LocationCode AS InitialLocationCode,
        c.LocationName AS InitialLocationName,
        c.LOGACTIONTM AS InitialAuditTimestamp,
        c.Tbl_Pk AS InitialAuditRowId,
        ROW_NUMBER() OVER (
            PARTITION BY c.PersonFK
            ORDER BY c.LOGACTIONTM, c.Tbl_Pk
        ) AS rn
    FROM CurrentEmployees e
    INNER JOIN dbo.CFR_PERSONRELATION c
        ON c.PersonFK = e.PersonPK
       AND c.LOGACTION = N'INS'
)
SELECT
    f.*,
    HASHBYTES('SHA2_256', CONCAT(@RandomSeed, f.PersonPK)) AS RandomKey
INTO #EligiblePool
FROM FirstInsRanked f
WHERE f.rn = 1
  AND f.InitialJobTitle = @InitialJobTitle
  AND f.InitialLocationCode = @InitialLocationCode
  AND ABS(DATEDIFF(day, f.StartDate, f.InitialAuditTimestamp)) <= @HireAuditToleranceDays;

WITH Picked AS (
    SELECT TOP (@SampleSize) *
    FROM #EligiblePool
    ORDER BY RandomKey, PersonPK
)
SELECT
    ROW_NUMBER() OVER (ORDER BY RandomKey, PersonPK) AS SampleID,
    p.*
INTO #Cohort
FROM Picked p;

WITH AuditBase AS (
    SELECT
        c.SampleID,
        c.PersonPK,
        c.StartDate,
        a.Tbl_Pk AS AuditRowId,
        a.LOGACTION,
        a.LOGACTIONBY,
        a.LOGACTIONTM AS AuditTimestamp,
        a.TxnID,
        NULLIF(LTRIM(RTRIM(a.JobTitle)), N'') AS JobTitle,
        NULLIF(LTRIM(RTRIM(a.JobNumber)), N'') AS JobNumber,
        a.LocationCode,
        a.LocationName,
        a.CurrentPositionStartDate,
        a.PositionEntryDate
    FROM #Cohort c
    INNER JOIN dbo.CFR_PERSONRELATION a
        ON a.PersonFK = c.PersonPK
    WHERE a.LOGACTION IN (N'INS', N'UPD')
)
SELECT
    b.*,
    LAG(b.JobTitle) OVER (
        PARTITION BY b.PersonPK
        ORDER BY b.AuditTimestamp, b.AuditRowId
    ) AS PreviousJobTitle,
    LAG(b.JobNumber) OVER (
        PARTITION BY b.PersonPK
        ORDER BY b.AuditTimestamp, b.AuditRowId
    ) AS PreviousJobNumber
INTO #AuditOrdered
FROM AuditBase b;

SELECT
    a.SampleID,
    a.PersonPK,
    ROW_NUMBER() OVER (
        PARTITION BY a.PersonPK
        ORDER BY a.AuditTimestamp, a.AuditRowId
    ) AS TitleChangeNumber,
    a.AuditRowId,
    a.TxnID,
    a.LOGACTION,
    a.LOGACTIONBY,
    a.AuditTimestamp AS TitleChangeTimestamp,
    a.PreviousJobTitle,
    a.JobTitle AS NewJobTitle,
    a.PreviousJobNumber,
    a.JobNumber AS NewJobNumber,
    a.LocationCode,
    a.LocationName
INTO #TitleChanges
FROM #AuditOrdered a
WHERE a.LOGACTION = N'UPD'
  AND ISNULL(a.JobTitle, N'') <> ISNULL(a.PreviousJobTitle, N'');

WITH ChangeSummary AS (
    SELECT
        t.PersonPK,
        COUNT(*) AS TitleChangeCount,
        MIN(t.TitleChangeTimestamp) AS FirstTitleChangeTimestamp,
        MAX(t.TitleChangeTimestamp) AS LatestTitleChangeTimestamp
    FROM #TitleChanges t
    GROUP BY t.PersonPK
),
FirstChange AS (
    SELECT
        t.*,
        ROW_NUMBER() OVER (
            PARTITION BY t.PersonPK
            ORDER BY t.TitleChangeTimestamp, t.AuditRowId
        ) AS rn
    FROM #TitleChanges t
),
SummaryBase AS (
    SELECT
        c.SampleID,
        c.PersonPK,
        c.PersonNumber,
        c.EmployeeName,
        c.Email,
        c.Country,
        c.Division,
        c.Department,
        c.StartDate,
        DATEDIFF(day, c.StartDate, @AsOfDate) / 365.25 AS TenureYears,
        c.InitialJobTitle,
        c.InitialJobNumber,
        c.InitialAuditTimestamp,
        c.CurrentJobTitle,
        c.CurrentJobNumber,
        c.LocationCode AS CurrentLocationCode,
        c.LocationName AS CurrentLocationName,
        s.TitleChangeCount,
        s.FirstTitleChangeTimestamp,
        DATEDIFF(day, c.StartDate, s.FirstTitleChangeTimestamp) AS DaysToFirstTitleChange,
        f.NewJobTitle AS FirstChangedToTitle,
        s.LatestTitleChangeTimestamp
    FROM #Cohort c
    LEFT JOIN ChangeSummary s
        ON s.PersonPK = c.PersonPK
    LEFT JOIN FirstChange f
        ON f.PersonPK = c.PersonPK
       AND f.rn = 1
),
Ranked AS (
    SELECT
        s.*,
        NTILE(3) OVER (
            ORDER BY
                CASE WHEN s.DaysToFirstTitleChange IS NULL THEN 1 ELSE 0 END,
                s.DaysToFirstTitleChange,
                s.SampleID
        ) AS SpeedTertile
    FROM SummaryBase s
)
SELECT
    r.*,
    CASE r.SpeedTertile
        WHEN 1 THEN N'Fastest third'
        WHEN 2 THEN N'Middle third'
        WHEN 3 THEN N'Slowest third'
    END AS PromotionSpeedGroup
INTO #CohortSummary
FROM Ranked r;

/*
Training comparisons use a landmark design. Employees whose first title change
occurred before the end of the early-training window are retained in the journey
cohort but excluded from course-rate comparisons. The remaining employees all
have the same 180-day pre-promotion exposure window and are re-ranked into tertiles.
*/
WITH EligibleForTrainingComparison AS (
    SELECT
        s.PersonPK,
        NTILE(3) OVER (ORDER BY s.DaysToFirstTitleChange, s.SampleID) AS TrainingSpeedTertile
    FROM #CohortSummary s
    WHERE s.DaysToFirstTitleChange >= @EarlyTrainingDays
)
SELECT
    e.PersonPK,
    e.TrainingSpeedTertile,
    CASE e.TrainingSpeedTertile
        WHEN 1 THEN N'Fastest third'
        WHEN 2 THEN N'Middle third'
        WHEN 3 THEN N'Slowest third'
    END AS TrainingSpeedGroup
INTO #TrainingGroups
FROM EligibleForTrainingComparison e;

SELECT DISTINCT
    s.SampleID,
    s.PersonPK,
    fa.DimActivityId,
    COALESCE(NULLIF(da.ActivityCode, N''), CONCAT(N'ActivityID:', fa.DimActivityId)) AS ActivityCode,
    da.ActivityName,
    da.ActivityType,
    da.ActivityPrimaryDomain,
    CAST(fa.EndDate AS date) AS CompletionDate
INTO #Training180
FROM #CohortSummary s
INNER JOIN #TrainingGroups g
    ON g.PersonPK = s.PersonPK
INNER JOIN Analytics.FactActivityAttempt fa
    ON fa.EmployeeSourceId = s.PersonPK
INNER JOIN Analytics.DimActivity da
    ON da.DimActivityId = fa.DimActivityId
WHERE fa.CompletionStatus = N'Completed'
  AND fa.EndDate >= s.StartDate
  AND fa.EndDate < DATEADD(day, @EarlyTrainingDays, s.StartDate)
  AND fa.EndDate < s.FirstTitleChangeTimestamp;

/* Result set 1: cohort-level metrics. */
SELECT
    @AsOfDate AS AsOfDate,
    @InitialJobTitle AS InitialJobTitle,
    @HireStartDate AS HireStartDate,
    @HireEndDateExclusive AS HireEndDateExclusive,
    @InitialLocationCode AS InitialLocationCode,
    @SampleSize AS RequestedSampleSize,
    COUNT(*) AS EligiblePoolSize,
    (SELECT COUNT(*) FROM #CohortSummary) AS SelectedEmployees,
    (SELECT COUNT(*) FROM #CohortSummary WHERE FirstTitleChangeTimestamp IS NOT NULL) AS EmployeesWithTitleChange,
    (SELECT COUNT(*) FROM #TrainingGroups) AS EmployeesInTrainingComparison,
    (SELECT COUNT(*) FROM #CohortSummary) - (SELECT COUNT(*) FROM #TrainingGroups) AS EmployeesExcludedFromTrainingComparison,
    (SELECT MIN(DaysToFirstTitleChange) FROM #CohortSummary) AS FastestDaysToFirstTitleChange,
    (SELECT AVG(CAST(DaysToFirstTitleChange AS decimal(18,1))) FROM #CohortSummary) AS AverageDaysToFirstTitleChange,
    (SELECT MAX(DaysToFirstTitleChange) FROM #CohortSummary) AS SlowestDaysToFirstTitleChange,
    @EarlyTrainingDays AS EarlyTrainingWindowDays,
    @HireAuditToleranceDays AS HireAuditToleranceDays,
    @RandomSeed AS RandomSeed
FROM #EligiblePool;

/* Result set 2: selected employees and headline journey metrics. */
SELECT
    s.*,
    g.TrainingSpeedGroup,
    (SELECT COUNT(DISTINCT t.DimActivityId) FROM #Training180 t WHERE t.PersonPK = s.PersonPK) AS DistinctEarlyTrainingActivities
FROM #CohortSummary s
LEFT JOIN #TrainingGroups g
    ON g.PersonPK = s.PersonPK
ORDER BY s.SampleID;

/* Result set 3: title-change journey rows. */
SELECT
    t.SampleID,
    s.EmployeeName,
    s.PersonNumber,
    t.TitleChangeNumber,
    t.TitleChangeTimestamp,
    DATEDIFF(day, s.StartDate, t.TitleChangeTimestamp) AS DaysFromStart,
    t.PreviousJobTitle,
    t.NewJobTitle,
    t.PreviousJobNumber,
    t.NewJobNumber,
    t.LocationCode,
    t.LocationName,
    t.LOGACTION,
    t.LOGACTIONBY,
    t.TxnID,
    t.AuditRowId
FROM #TitleChanges t
INNER JOIN #CohortSummary s
    ON s.PersonPK = t.PersonPK
ORDER BY t.SampleID, t.TitleChangeTimestamp, t.AuditRowId;

/* Result set 4: course-level early-training comparison by speed tertile. */
WITH GroupSizes AS (
    SELECT
        SUM(CASE WHEN TrainingSpeedGroup = N'Fastest third' THEN 1 ELSE 0 END) AS FastGroupSize,
        SUM(CASE WHEN TrainingSpeedGroup = N'Middle third' THEN 1 ELSE 0 END) AS MiddleGroupSize,
        SUM(CASE WHEN TrainingSpeedGroup = N'Slowest third' THEN 1 ELSE 0 END) AS SlowGroupSize
    FROM #TrainingGroups
),
CourseUptake AS (
    SELECT
        t.ActivityCode,
        MAX(t.ActivityName) AS ActivityName,
        MAX(t.ActivityType) AS ActivityType,
        MAX(t.ActivityPrimaryDomain) AS ActivityPrimaryDomain,
        COUNT(DISTINCT t.PersonPK) AS TotalLearners,
        COUNT(DISTINCT CASE WHEN g.TrainingSpeedGroup = N'Fastest third' THEN t.PersonPK END) AS FastLearners,
        COUNT(DISTINCT CASE WHEN g.TrainingSpeedGroup = N'Middle third' THEN t.PersonPK END) AS MiddleLearners,
        COUNT(DISTINCT CASE WHEN g.TrainingSpeedGroup = N'Slowest third' THEN t.PersonPK END) AS SlowLearners
    FROM #Training180 t
    INNER JOIN #TrainingGroups g
        ON g.PersonPK = t.PersonPK
    GROUP BY t.ActivityCode
)
SELECT
    u.ActivityCode,
    u.ActivityName,
    u.ActivityType,
    u.ActivityPrimaryDomain,
    u.TotalLearners,
    u.FastLearners,
    CAST(u.FastLearners AS decimal(9,4)) / NULLIF(g.FastGroupSize, 0) AS FastRate,
    u.MiddleLearners,
    CAST(u.MiddleLearners AS decimal(9,4)) / NULLIF(g.MiddleGroupSize, 0) AS MiddleRate,
    u.SlowLearners,
    CAST(u.SlowLearners AS decimal(9,4)) / NULLIF(g.SlowGroupSize, 0) AS SlowRate,
    CAST(u.FastLearners AS decimal(9,4)) / NULLIF(g.FastGroupSize, 0)
      - CAST(u.SlowLearners AS decimal(9,4)) / NULLIF(g.SlowGroupSize, 0) AS FastMinusSlowRate,
    CASE
        WHEN u.SlowLearners = 0 THEN NULL
        ELSE
            (CAST(u.FastLearners AS decimal(18,6)) / NULLIF(g.FastGroupSize, 0))
            / (CAST(u.SlowLearners AS decimal(18,6)) / NULLIF(g.SlowGroupSize, 0))
    END AS FastToSlowRateRatio
FROM CourseUptake u
CROSS JOIN GroupSizes g
WHERE u.TotalLearners >= 2
ORDER BY FastMinusSlowRate DESC, u.FastLearners DESC, u.TotalLearners DESC, u.ActivityCode;

/* Result set 5: person-course evidence supporting the comparison. */
SELECT
    t.SampleID,
    s.EmployeeName,
    s.PersonNumber,
    g.TrainingSpeedGroup,
    s.DaysToFirstTitleChange,
    t.ActivityCode,
    t.ActivityName,
    t.ActivityType,
    t.ActivityPrimaryDomain,
    t.CompletionDate,
    DATEDIFF(day, s.StartDate, t.CompletionDate) AS DaysFromStartToCompletion
FROM #Training180 t
INNER JOIN #CohortSummary s
    ON s.PersonPK = t.PersonPK
INNER JOIN #TrainingGroups g
    ON g.PersonPK = t.PersonPK
ORDER BY t.SampleID, t.CompletionDate, t.ActivityCode;
