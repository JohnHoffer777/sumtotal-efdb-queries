/*
PJ audience due-day detail for the last year.

This file exposes each current PJ activity-to-audience requirement row,
including the configured DueDays value and the audience label.
*/

DECLARE @WindowStart datetime = CAST('2025-06-15T00:00:00' AS datetime);
DECLARE @WindowEnd datetime = CAST('2026-06-15T00:00:00' AS datetime);

SELECT
    aar.ActivityFK,
    ta.Code AS ActivityCode,
    ta.ActivityName,
    CAST(ta.CreationDt AS datetime) AS ActivityCreateDate,
    ta.Active AS ActivityActive,
    ta.IsDeleted AS ActivityIsDeleted,
    aar.AudienceFK,
    aud.Aud_Code AS AudienceCode,
    aud.Aud_Name AS AudienceName,
    aud.Aud_ActiveInd AS AudienceActive,
    aud.Aud_IsArchived AS AudienceIsArchived,
    aar.ReqInd,
    aar.DueRule,
    aar.DueDays AS ConfiguredDueDays,
    aar.PlanDate,
    aar.DueDate,
    DATEDIFF(DAY, CAST(aar.PlanDate AS date), CAST(aar.DueDate AS date)) AS CalendarDueDaysFromPlanToDue,
    aar.StartRule,
    aar.StartDate,
    aar.StartDays,
    aar.IgnoreCompletion,
    aar.CompletionCutoffDate,
    aar.LstUpd AS RequirementLastUpdated,
    aar.UsrName AS RequirementLastUpdatedBy,
    aar.OwnerFK,
    aar.TimeZoneFK,
    aar.ArchivalDate
FROM dbo.TBL_TMX_ACTAUDREQ aar
INNER JOIN dbo.TBL_TMX_ACTIVITY ta
    ON ta.Activity_PK = aar.ActivityFK
LEFT JOIN dbo.TBL_TMX_AUDIENCE aud
    ON aud.Aud_PK = aar.AudienceFK
WHERE ta.Code LIKE 'PJ%'
  AND ta.CreationDt IS NOT NULL
  AND ta.CreationDt >= @WindowStart
  AND ta.CreationDt < @WindowEnd
  AND ISNULL(aar.ReqInd, 0) = 1
  AND aar.ArchivalDate IS NULL
ORDER BY
    ta.Code,
    aar.DueDays,
    aud.Aud_Name,
    aar.AudienceFK;
