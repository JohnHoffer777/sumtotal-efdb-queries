WITH ActiveCurricula AS (
    SELECT
        c.Activity_PK AS CurriculumActivityPK,
        c.Code AS CurriculumCode,
        c.ActivityName AS CurriculumName
    FROM dbo.TBL_TMX_ACTIVITY c
    INNER JOIN dbo.ACTLABEL cl
        ON cl.ActLabel_PK = c.ActivityLabelFK
    WHERE cl.ActLabel_Name = 'Curriculum'
      AND c.Active = 1
      AND ISNULL(c.IsDeleted, 0) = 0
),
RequiredAttempts AS (
    SELECT DISTINCT
        far.EmployeeSourceId AS EmpFK,
        far.OriginalActivitySourceId AS CurriculumActivityPK,
        far.ActivitySourceId AS ChildActivityPK,
        faa.RegistrationSourceId,
        faa.RegistrationDate
    FROM Analytics.FactActivityAttemptRequired far
    INNER JOIN ActiveCurricula c
        ON c.CurriculumActivityPK = far.OriginalActivitySourceId
    INNER JOIN Analytics.FactActivityAttempt faa
        ON faa.FactActivityAttemptId = far.FactActivityAttemptId
    WHERE far.IsRequired = 1
      AND far.OriginalActivitySourceId <> far.ActivitySourceId
      AND faa.RegistrationDate IS NOT NULL
      AND ISNULL(faa.RegistrationStatusValue, -1) IN (0, 4, 5, 10)
),
SequencedRegistrations AS (
    SELECT
        ra.*,
        ROW_NUMBER() OVER (
            PARTITION BY ra.EmpFK, ra.CurriculumActivityPK, ra.ChildActivityPK
            ORDER BY ra.RegistrationDate, ra.RegistrationSourceId
        ) AS RegistrationNumber
    FROM RequiredAttempts ra
),
RepeatedChildActivities AS (
    SELECT
        EmpFK,
        CurriculumActivityPK,
        ChildActivityPK,
        COUNT(*) AS RegistrationCount,
        SUM(CASE
            WHEN RegistrationNumber > 1
             AND RegistrationDate >= '2026-01-01'
            THEN 1 ELSE 0
        END) AS ReRegistrationEventsIn2026,
        MIN(RegistrationDate) AS FirstRegistrationDate,
        MAX(RegistrationDate) AS LastRegistrationDate
    FROM SequencedRegistrations
    GROUP BY EmpFK, CurriculumActivityPK, ChildActivityPK
    HAVING COUNT(*) > 1
),
PersonCurriculumCases AS (
    SELECT
        EmpFK,
        CurriculumActivityPK,
        COUNT(*) AS ReRegisteredChildActivityCount,
        SUM(RegistrationCount - 1) AS ExtraRegistrationEventCount,
        SUM(ReRegistrationEventsIn2026) AS ReRegistrationEventsIn2026,
        MIN(FirstRegistrationDate) AS FirstObservedRegistrationDate,
        MAX(LastRegistrationDate) AS LastObservedRegistrationDate
    FROM RepeatedChildActivities
    GROUP BY EmpFK, CurriculumActivityPK
)
SELECT
    pcc.EmpFK AS EmployeeSourceId,
    de.EmployeeName,
    ac.CurriculumActivityPK,
    ac.CurriculumCode,
    ac.CurriculumName,
    pcc.ReRegisteredChildActivityCount,
    pcc.ExtraRegistrationEventCount,
    pcc.ReRegistrationEventsIn2026,
    pcc.FirstObservedRegistrationDate,
    pcc.LastObservedRegistrationDate
FROM PersonCurriculumCases pcc
INNER JOIN ActiveCurricula ac
    ON ac.CurriculumActivityPK = pcc.CurriculumActivityPK
LEFT JOIN Analytics.DimEmployee de
    ON de.SourceId = pcc.EmpFK
ORDER BY
    pcc.ExtraRegistrationEventCount DESC,
    pcc.ReRegisteredChildActivityCount DESC,
    pcc.LastObservedRegistrationDate DESC,
    ac.CurriculumName,
    pcc.EmpFK;
