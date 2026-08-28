WITH ActiveCurricula AS (
    SELECT
        c.Activity_PK AS CurriculumActivityPK,
        c.Code AS CurriculumCode,
        c.ActivityName AS CurriculumName,
        c.LstUpd AS CurriculumLastUpdated
    FROM dbo.TBL_TMX_ACTIVITY c
    INNER JOIN dbo.ACTLABEL cl
        ON cl.ActLabel_PK = c.ActivityLabelFK
    WHERE cl.ActLabel_Name = 'Curriculum'
      AND c.Active = 1
      AND ISNULL(c.IsDeleted, 0) = 0
),
BundledActivities AS (
    SELECT
        c.CurriculumActivityPK,
        child.Activity_PK AS ChildActivityPK,
        COALESCE(NULLIF(child.ReferenceActFK, 0), child.Activity_PK) AS ReferencedActivityPK,
        child.Active AS ChildActive,
        childLabel.ActLabel_Name AS ChildActivityType
    FROM ActiveCurricula c
    LEFT JOIN dbo.TBL_TMX_ACTIVITY child
        ON child.RootActivityFK = c.CurriculumActivityPK
       AND child.Activity_PK <> c.CurriculumActivityPK
       AND ISNULL(child.IsDeleted, 0) = 0
    LEFT JOIN dbo.ACTLABEL childLabel
        ON childLabel.ActLabel_PK = child.ActivityLabelFK
)
SELECT
    c.CurriculumActivityPK,
    c.CurriculumCode,
    c.CurriculumName,
    c.CurriculumLastUpdated,
    COUNT(b.ChildActivityPK) AS BundledActivityCount,
    COUNT(DISTINCT b.ReferencedActivityPK) AS DistinctReferencedActivityCount,
    SUM(CASE WHEN b.ChildActive = 1 THEN 1 ELSE 0 END) AS ActiveBundledActivityCount,
    SUM(CASE WHEN b.ChildActivityType IN (
        'Course',
        'ILT Course',
        'OJT Course',
        'Ad Hoc Course',
        'Skillsoft Course',
        'PPD Knowledge Center Courses',
        'Skillsoft Live Course'
    ) THEN 1 ELSE 0 END) AS BundledCourseCount,
    COUNT(DISTINCT CASE WHEN b.ChildActivityType IN (
        'Course',
        'ILT Course',
        'OJT Course',
        'Ad Hoc Course',
        'Skillsoft Course',
        'PPD Knowledge Center Courses',
        'Skillsoft Live Course'
    ) THEN b.ReferencedActivityPK END) AS DistinctReferencedCourseCount,
    SUM(CASE WHEN b.ChildActivityType = 'Document' THEN 1 ELSE 0 END) AS DocumentCount,
    SUM(CASE WHEN b.ChildActivityType IN ('Assessment', 'Quick Assessment') THEN 1 ELSE 0 END) AS AssessmentCount,
    SUM(CASE WHEN b.ChildActivityType = 'Curriculum' THEN 1 ELSE 0 END) AS NestedCurriculumCount,
    SUM(CASE WHEN b.ChildActivityType IS NOT NULL
              AND b.ChildActivityType NOT IN (
                  'Course',
                  'ILT Course',
                  'OJT Course',
                  'Ad Hoc Course',
                  'Skillsoft Course',
                  'PPD Knowledge Center Courses',
                  'Skillsoft Live Course',
                  'Document',
                  'Assessment',
                  'Quick Assessment',
                  'Curriculum'
              )
             THEN 1 ELSE 0 END) AS OtherActivityCount
FROM ActiveCurricula c
LEFT JOIN BundledActivities b
    ON b.CurriculumActivityPK = c.CurriculumActivityPK
GROUP BY
    c.CurriculumActivityPK,
    c.CurriculumCode,
    c.CurriculumName,
    c.CurriculumLastUpdated
ORDER BY
    c.CurriculumName,
    c.CurriculumActivityPK;
