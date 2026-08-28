DECLARE @StartDate datetime = CAST('2026-04-01T00:00:00' AS datetime);
DECLARE @EndDate datetime = CAST('2026-05-01T00:00:00' AS datetime);
DECLARE @SessionGapSeconds int = 1800;

WITH employee_ranked AS (
    SELECT
        de.*,
        ROW_NUMBER() OVER (
            PARTITION BY de.SourceId
            ORDER BY
                CASE WHEN de.IsCurrent = 1 THEN 0 ELSE 1 END,
                ISNULL(de.EffectiveEndDate, CAST('9999-12-31' AS datetime)) DESC,
                de.DimEmployeeID DESC
        ) AS employee_rank
    FROM Analytics.DimEmployee de
    WHERE de.SourceId IS NOT NULL
),
employee_one AS (
    SELECT *
    FROM employee_ranked
    WHERE employee_rank = 1
),
attempt_employee AS (
    SELECT
        faa.FactActivityAttemptId,
        COALESCE(faa.EmployeeSourceId, de.SourceId) AS user_id
    FROM Analytics.FactActivityAttempt faa
    LEFT JOIN Analytics.DimEmployee de
        ON de.DimEmployeeID = faa.DimEmployeeId
),
events AS (
    SELECT
        ulh.PersonFK AS user_id,
        CAST(ulh.LoginDate AS datetime) AS event_ts,
        CAST('login' AS varchar(20)) AS event_type,
        CAST(NULL AS varchar(64)) AS attempt_key,
        CAST(NULL AS int) AS activity_id,
        CAST(NULL AS int) AS dim_activity_id,
        CAST(ulh.UserLoginHistoryPK AS varchar(64)) AS event_key,
        1 AS event_order
    FROM dbo.USERLOGINHISTORY ulh
    WHERE ulh.PersonFK IS NOT NULL
      AND ulh.LoginDate >= @StartDate
      AND ulh.LoginDate < @EndDate

    UNION ALL

    SELECT
        ae.user_id,
        CAST(faa.StartDate AS datetime) AS event_ts,
        CAST('attempt_start' AS varchar(20)) AS event_type,
        COALESCE(
            CAST(faa.AttemptSourceId_Big AS varchar(64)),
            CAST(faa.AttemptSourceId AS varchar(64)),
            CAST(faa.FactActivityAttemptId AS varchar(64))
        ) AS attempt_key,
        faa.ActivitySourceId AS activity_id,
        faa.DimActivityId AS dim_activity_id,
        CAST(faa.FactActivityAttemptId AS varchar(64)) AS event_key,
        2 AS event_order
    FROM Analytics.FactActivityAttempt faa
    INNER JOIN attempt_employee ae
        ON ae.FactActivityAttemptId = faa.FactActivityAttemptId
    WHERE ae.user_id IS NOT NULL
      AND faa.StartDate >= @StartDate
      AND faa.StartDate < @EndDate

    UNION ALL

    SELECT
        ae.user_id,
        CAST(faa.EndDate AS datetime) AS event_ts,
        CAST('attempt_end' AS varchar(20)) AS event_type,
        COALESCE(
            CAST(faa.AttemptSourceId_Big AS varchar(64)),
            CAST(faa.AttemptSourceId AS varchar(64)),
            CAST(faa.FactActivityAttemptId AS varchar(64))
        ) AS attempt_key,
        faa.ActivitySourceId AS activity_id,
        faa.DimActivityId AS dim_activity_id,
        CAST(faa.FactActivityAttemptId AS varchar(64)) AS event_key,
        3 AS event_order
    FROM Analytics.FactActivityAttempt faa
    INNER JOIN attempt_employee ae
        ON ae.FactActivityAttemptId = faa.FactActivityAttemptId
    WHERE ae.user_id IS NOT NULL
      AND faa.EndDate >= @StartDate
      AND faa.EndDate < @EndDate
),
ordered_events AS (
    SELECT
        e.*,
        LAG(e.event_ts) OVER (
            PARTITION BY e.user_id
            ORDER BY e.event_ts, e.event_order, e.event_key
        ) AS prior_event_ts
    FROM events e
    WHERE e.event_ts IS NOT NULL
),
marked_events AS (
    SELECT
        oe.*,
        CASE
            WHEN oe.prior_event_ts IS NULL THEN 1
            WHEN DATEDIFF(SECOND, oe.prior_event_ts, oe.event_ts) > @SessionGapSeconds THEN 1
            ELSE 0
        END AS new_session_flag
    FROM ordered_events oe
),
sessionized_events AS (
    SELECT
        me.*,
        SUM(me.new_session_flag) OVER (
            PARTITION BY me.user_id
            ORDER BY me.event_ts, me.event_order, me.event_key
            ROWS UNBOUNDED PRECEDING
        ) AS session_number
    FROM marked_events me
),
session_rollup AS (
    SELECT
        se.user_id,
        CONCAT(CAST(se.user_id AS varchar(64)), '-', CAST(se.session_number AS varchar(20))) AS session_id,
        MIN(se.event_ts) AS session_start_ts,
        MAX(se.event_ts) AS session_end_ts,
        DATEDIFF(SECOND, MIN(se.event_ts), MAX(se.event_ts)) AS session_duration_seconds,
        COUNT(*) AS total_event_count,
        SUM(CASE WHEN se.event_type = 'login' THEN 1 ELSE 0 END) AS login_event_count,
        SUM(CASE WHEN se.event_type = 'attempt_start' THEN 1 ELSE 0 END) AS attempt_start_count,
        SUM(CASE WHEN se.event_type = 'attempt_end' THEN 1 ELSE 0 END) AS attempt_end_count,
        COUNT(DISTINCT CASE WHEN se.attempt_key IS NOT NULL THEN se.attempt_key END) AS attempt_records_in_session,
        COUNT(DISTINCT CASE WHEN se.dim_activity_id IS NOT NULL THEN se.dim_activity_id END) AS distinct_activity_count,
        MAX(CASE WHEN se.event_type = 'attempt_start' THEN 1 ELSE 0 END) AS has_attempt_start,
        MAX(CASE WHEN se.event_type = 'attempt_end' THEN 1 ELSE 0 END) AS has_attempt_end,
        CAST(0 AS int) AS has_lrs_attempt
    FROM sessionized_events se
    GROUP BY se.user_id, se.session_number
)
SELECT
    sr.user_id,
    sr.session_id,
    sr.session_start_ts,
    sr.session_end_ts,
    sr.session_duration_seconds,
    sr.total_event_count,
    sr.login_event_count,
    sr.attempt_start_count,
    sr.attempt_end_count,
    sr.attempt_records_in_session,
    sr.distinct_activity_count,
    sr.has_attempt_start,
    sr.has_attempt_end,
    sr.has_lrs_attempt,
    COALESCE(eo.UserName, CAST(sr.user_id AS nvarchar(64))) AS UserName,
    COALESCE(NULLIF(eo.EmployeeName, ''), NULLIF(eo.FullName, ''), CAST(sr.user_id AS nvarchar(64))) AS EmployeeName,
    COALESCE(eo.UserType, '') AS UserType,
    ISNULL(eo.IsGuestuser, 0) AS IsGuestuser,
    ISNULL(eo.IsSuperAdmin, 0) AS IsSuperAdmin,
    CASE
        WHEN UPPER(COALESCE(eo.UserName, '')) LIKE '%STMONITOR%'
          OR UPPER(COALESCE(eo.EmployeeName, '')) LIKE '%STMONITOR%'
        THEN 1
        ELSE 0
    END AS is_stmonitor_only,
    CASE
        WHEN ISNULL(eo.IsGuestuser, 0) = 1 THEN 1
        WHEN ISNULL(eo.IsSuperAdmin, 0) = 1 THEN 1
        WHEN COALESCE(eo.UserType, '') NOT IN ('', 'Normal') THEN 1
        WHEN UPPER(COALESCE(eo.UserName, '')) LIKE '%STMONITOR%' THEN 1
        WHEN UPPER(COALESCE(eo.EmployeeName, '')) LIKE '%STMONITOR%' THEN 1
        ELSE 0
    END AS is_obvious_nonhuman
FROM session_rollup sr
LEFT JOIN employee_one eo
    ON eo.SourceId = sr.user_id
ORDER BY sr.session_start_ts, sr.user_id, sr.session_id;
