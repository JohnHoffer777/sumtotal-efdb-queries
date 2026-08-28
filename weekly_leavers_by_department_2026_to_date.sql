/*
Weekly leavers by department for 2026 through the database's current date.

Definition:
  - One leaver = one distinct dbo.Person.PersonPK whose EndDate falls in scope.
  - Department = dbo.PersonOptional1.Text5.
  - Weeks run Monday through Sunday and are labeled using ISO week numbering.
  - The first and current weeks may be partial because the reporting window is
    bounded to 2026-01-01 through today, inclusive.
  - EndDate is the only lifecycle/status filter; current Active and Deleted
    flags do not remove a qualifying termination event.
*/

DECLARE @ReportStart date = '2026-01-01';
DECLARE @DataThroughDate date = CAST(GETDATE() AS date);
DECLARE @EndExclusive date = DATEADD(day, 1, @DataThroughDate);

WITH leavers AS (
    SELECT
        p.PersonPK,
        CAST(p.EndDate AS date) AS TerminationDate,
        DATEADD(
            day,
            -DATEDIFF(day, CONVERT(date, '19000101'), CAST(p.EndDate AS date)) % 7,
            CAST(p.EndDate AS date)
        ) AS WeekStart,
        COALESCE(NULLIF(LTRIM(RTRIM(po.Text5)), ''), '(Unspecified)') AS Department
    FROM dbo.Person AS p
    LEFT JOIN dbo.PersonOptional1 AS po
        ON po.PersonFK = p.PersonPK
    WHERE p.EndDate >= @ReportStart
      AND p.EndDate < @EndExclusive
)
SELECT
    CONCAT(
        YEAR(DATEADD(day, 3, l.WeekStart)),
        '-W',
        RIGHT(CONCAT('0', DATEPART(ISO_WEEK, l.WeekStart)), 2)
    ) AS CalendarWeek,
    CONVERT(char(10), l.WeekStart, 23) AS WeekStart,
    CONVERT(char(10), DATEADD(day, 6, l.WeekStart), 23) AS WeekEnd,
    l.Department,
    COUNT(DISTINCT l.PersonPK) AS Leavers
FROM leavers AS l
GROUP BY
    l.WeekStart,
    l.Department
ORDER BY
    l.WeekStart,
    l.Department;
