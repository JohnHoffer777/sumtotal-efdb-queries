import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


SKILLSOFT_2025_WEEKLY_BASELINE = {
    1: 320,
    2: 930,
    3: 677,
    4: 534,
    5: 515,
    6: 473,
    7: 519,
    8: 529,
    9: 767,
    10: 472,
    11: 357,
    12: 318,
    13: 373,
    14: 263,
    15: 289,
    16: 350,
    17: 303,
    18: 251,
    19: 264,
    20: 240,
    21: 225,
    22: 217,
    23: 192,
    24: 241,
    25: 265,
    26: 282,
    27: 324,
    28: 221,
    29: 213,
    30: 216,
    31: 186,
    32: 163,
    33: 156,
    34: 198,
    35: 147,
    36: 140,
    37: 152,
    38: 146,
    39: 157,
    40: 111,
    41: 171,
    42: 122,
    43: 146,
    44: 117,
    45: 170,
    46: 159,
    47: 144,
    48: 64,
}

DEFAULT_CONTRACT_START_DATES = {
    2025: date(2025, 1, 31),
    2026: date(2026, 2, 1),
}


def parse_iso_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def get_contract_week(dt_value, contract_start_date):
    if isinstance(dt_value, str):
        dt_value = parse_iso_date(dt_value[:10])
    if isinstance(contract_start_date, str):
        contract_start_date = parse_iso_date(contract_start_date)
    if dt_value < contract_start_date:
        return 0
    return ((dt_value - contract_start_date).days // 7) + 1


def get_week_date_range(contract_start_date, contract_week):
    start = contract_start_date + timedelta(days=(contract_week - 1) * 7)
    end = start + timedelta(days=7)
    return start, end


def sql_date(value):
    return value.strftime("%Y-%m-%d")


def sql_date_id(value):
    return int(value.strftime("%Y%m%d"))


def build_skillsoft_base_cte(start_date, end_date, contract_start_date):
    usage_date = "CAST(COALESCE(faa.EndDate, faa.StartDate) AS date)"
    week_expr = f"(DATEDIFF(DAY, CAST('{sql_date(contract_start_date)}' AS date), {usage_date}) / 7) + 1"
    return f"""
WITH skillsoft_attempts AS (
    SELECT
        {week_expr} AS contract_week,
        {usage_date} AS usage_date,
        COALESCE(NULLIF(da.ActivityCode, ''), ta.Code) AS activity_code,
        COALESCE(NULLIF(da.ActivityName, ''), ta.ActivityName) AS activity_name,
        COALESCE(CAST(faa.EmployeeSourceId AS varchar(64)), CAST(faa.DimEmployeeId AS varchar(64))) AS learner_id,
        faa.AttemptSourceId,
        faa.CompletionStatus,
        faa.CompletionStatusValue
    FROM Analytics.FactActivityAttempt faa
    INNER JOIN Analytics.DimActivity da
        ON da.DimActivityId = faa.DimActivityId
    LEFT JOIN TBL_TMX_ACTIVITY ta
        ON ta.Activity_PK = da.SourceId
    WHERE COALESCE(NULLIF(da.ActivityCode, ''), ta.Code) LIKE 'SKIL_%'
      AND {usage_date} >= CAST('{sql_date(start_date)}' AS date)
      AND {usage_date} < CAST('{sql_date(end_date)}' AS date)
)
"""


def build_skillsoft_weekly_usage_query(start_date, end_date, contract_start_date, analysis_year, start_week, end_week):
    base_cte = build_skillsoft_base_cte(start_date, end_date, contract_start_date)
    return f"""
{base_cte}
SELECT
    {analysis_year} AS analysis_year,
    contract_week,
    COUNT(DISTINCT learner_id) AS distinct_users,
    COUNT(*) AS total_attempts,
    SUM(CASE WHEN CompletionStatus = 'Completed' OR CompletionStatusValue = '1' THEN 1 ELSE 0 END) AS total_completions,
    COUNT(DISTINCT activity_code) AS distinct_activities
FROM skillsoft_attempts
WHERE contract_week BETWEEN {start_week} AND {end_week}
GROUP BY contract_week
ORDER BY contract_week;
""".strip()


def build_skillsoft_top_drivers_query(start_date, end_date, contract_start_date, analysis_year, start_week, end_week, top_n=10):
    base_cte = build_skillsoft_base_cte(start_date, end_date, contract_start_date)
    return f"""
{base_cte},
weekly_totals AS (
    SELECT
        contract_week,
        COUNT(DISTINCT learner_id) AS week_distinct_users
    FROM skillsoft_attempts
    WHERE contract_week BETWEEN {start_week} AND {end_week}
    GROUP BY contract_week
),
activity_rollup AS (
    SELECT
        {analysis_year} AS analysis_year,
        contract_week,
        activity_code,
        activity_name,
        COUNT(DISTINCT learner_id) AS distinct_users,
        COUNT(*) AS attempts,
        SUM(CASE WHEN CompletionStatus = 'Completed' OR CompletionStatusValue = '1' THEN 1 ELSE 0 END) AS completions,
        ROW_NUMBER() OVER (
            PARTITION BY contract_week
            ORDER BY COUNT(DISTINCT learner_id) DESC, COUNT(*) DESC, activity_code
        ) AS driver_rank
    FROM skillsoft_attempts
    WHERE contract_week BETWEEN {start_week} AND {end_week}
    GROUP BY contract_week, activity_code, activity_name
)
SELECT
    ar.analysis_year,
    ar.contract_week,
    ar.activity_code,
    ar.activity_name,
    ar.distinct_users,
    ar.attempts,
    ar.completions,
    CAST(CASE WHEN wt.week_distinct_users = 0 THEN 0 ELSE (ar.distinct_users * 100.0) / wt.week_distinct_users END AS decimal(10,2)) AS share_of_week_volume,
    ar.driver_rank
FROM activity_rollup ar
INNER JOIN weekly_totals wt
    ON wt.contract_week = ar.contract_week
WHERE ar.driver_rank <= {top_n}
ORDER BY ar.contract_week, ar.driver_rank;
""".strip()


def build_skillsoft_year_pair_activity_query(comp_start_date, comp_end_date, curr_start_date, curr_end_date):
    return f"""
WITH paired_attempts AS (
    SELECT
        CASE
            WHEN COALESCE(faa.EndDateId, faa.StartDateId) >= {sql_date_id(comp_start_date)}
             AND COALESCE(faa.EndDateId, faa.StartDateId) < {sql_date_id(comp_end_date)}
                THEN 'comparison'
            WHEN COALESCE(faa.EndDateId, faa.StartDateId) >= {sql_date_id(curr_start_date)}
             AND COALESCE(faa.EndDateId, faa.StartDateId) < {sql_date_id(curr_end_date)}
                THEN 'current'
            ELSE NULL
        END AS sample_year,
        COALESCE(NULLIF(da.ActivityCode, ''), ta.Code) AS activity_code,
        COALESCE(NULLIF(da.ActivityName, ''), ta.ActivityName) AS activity_name,
        COALESCE(CAST(faa.EmployeeSourceId AS varchar(64)), CAST(faa.DimEmployeeId AS varchar(64))) AS learner_id
    FROM Analytics.FactActivityAttempt faa
    INNER JOIN Analytics.DimActivity da
        ON da.DimActivityId = faa.DimActivityId
    LEFT JOIN TBL_TMX_ACTIVITY ta
        ON ta.Activity_PK = da.SourceId
    WHERE COALESCE(NULLIF(da.ActivityCode, ''), ta.Code) LIKE 'SKIL_%'
      AND (
            (COALESCE(faa.EndDateId, faa.StartDateId) >= {sql_date_id(comp_start_date)} AND COALESCE(faa.EndDateId, faa.StartDateId) < {sql_date_id(comp_end_date)})
         OR (COALESCE(faa.EndDateId, faa.StartDateId) >= {sql_date_id(curr_start_date)} AND COALESCE(faa.EndDateId, faa.StartDateId) < {sql_date_id(curr_end_date)})
      )
)
SELECT
    activity_code,
    activity_name,
    COUNT(DISTINCT CASE WHEN sample_year = 'comparison' THEN learner_id END) AS comparison_year_users,
    COUNT(DISTINCT CASE WHEN sample_year = 'current' THEN learner_id END) AS current_year_users,
    COUNT(DISTINCT CASE WHEN sample_year = 'current' THEN learner_id END) - COUNT(DISTINCT CASE WHEN sample_year = 'comparison' THEN learner_id END) AS delta_users
FROM paired_attempts
WHERE sample_year IS NOT NULL
GROUP BY activity_code, activity_name
ORDER BY comparison_year_users DESC, current_year_users DESC, activity_code;
""".strip()


def rows_to_int_map(rows, key_field, value_field):
    return {int(row[key_field]): int(row[value_field]) for row in rows}


def safe_int(value):
    if value in (None, ""):
        return 0
    return int(float(value))


def safe_float(value):
    if value in (None, ""):
        return 0.0
    return float(value)


def summarize_weekly_comparison(comparison_rows, analysis_rows, start_week, end_week):
    comp_lookup = {safe_int(row["contract_week"]): row for row in comparison_rows}
    curr_lookup = {safe_int(row["contract_week"]): row for row in analysis_rows}
    weekly_summary = []
    comp_cumulative = 0
    curr_cumulative = 0

    for week in range(start_week, end_week + 1):
        comp_row = comp_lookup.get(week, {})
        curr_row = curr_lookup.get(week, {})
        comp_users = safe_int(comp_row.get("distinct_users"))
        curr_users = safe_int(curr_row.get("distinct_users"))
        comp_attempts = safe_int(comp_row.get("total_attempts"))
        curr_attempts = safe_int(curr_row.get("total_attempts"))
        comp_completions = safe_int(comp_row.get("total_completions"))
        curr_completions = safe_int(curr_row.get("total_completions"))

        comp_cumulative += comp_users
        curr_cumulative += curr_users
        delta_users = curr_users - comp_users
        delta_attempts = curr_attempts - comp_attempts
        delta_completions = curr_completions - comp_completions

        weekly_summary.append(
            {
                "contract_week": week,
                "comparison_distinct_users": comp_users,
                "comparison_total_attempts": comp_attempts,
                "comparison_total_completions": comp_completions,
                "analysis_distinct_users": curr_users,
                "analysis_total_attempts": curr_attempts,
                "analysis_total_completions": curr_completions,
                "delta_distinct_users": delta_users,
                "delta_total_attempts": delta_attempts,
                "delta_total_completions": delta_completions,
                "pct_delta_distinct_users": round((delta_users / comp_users) * 100, 2) if comp_users else None,
                "comparison_cumulative_users": comp_cumulative,
                "analysis_cumulative_users": curr_cumulative,
                "baseline_2025_users": SKILLSOFT_2025_WEEKLY_BASELINE.get(week),
                "baseline_delta_vs_analysis": curr_users - SKILLSOFT_2025_WEEKLY_BASELINE.get(week, 0),
            }
        )
    return weekly_summary


def group_rows_by_week(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[safe_int(row["contract_week"])].append(row)
    return grouped


def build_spike_analysis(comp_drivers_by_week, curr_drivers_by_week, comparison_year, analysis_year):
    comp_week2 = comp_drivers_by_week.get(2, [])
    curr_week2_lookup = {row["activity_code"]: row for row in curr_drivers_by_week.get(2, [])}
    spike_rows = []

    for row in comp_week2:
        code = row["activity_code"]
        curr_row = curr_week2_lookup.get(code, {})
        comp_users = safe_int(row["distinct_users"])
        curr_users = safe_int(curr_row.get("distinct_users"))
        spike_rows.append(
            {
                "activity_code": code,
                "activity_name": row["activity_name"],
                f"{comparison_year}_users": comp_users,
                f"{analysis_year}_users": curr_users,
                "delta_users": curr_users - comp_users,
                "share_of_spike_users": safe_float(row.get("share_of_week_volume")),
            }
        )

    spike_rows.sort(key=lambda item: item[f"{comparison_year}_users"], reverse=True)
    total_gap = sum(max(item[f"{comparison_year}_users"] - item[f"{analysis_year}_users"], 0) for item in spike_rows)
    top_three_gap = sum(max(item[f"{comparison_year}_users"] - item[f"{analysis_year}_users"], 0) for item in spike_rows[:3])
    return {
        "rows": spike_rows,
        "explained_gap_top_three_pct": round((top_three_gap / total_gap) * 100, 2) if total_gap else 0,
    }


def build_narrative_summary(report, analysis_year, comparison_year, start_week, end_week):
    weekly_summary = report["weekly_summary"]
    spike_analysis = report["spike_analysis"]
    missing_activities = report["missing_activities"]
    new_activities = report["new_activities"]

    total_curr = sum(row["analysis_distinct_users"] for row in weekly_summary)
    total_comp = sum(row["comparison_distinct_users"] for row in weekly_summary)
    delta_total = total_curr - total_comp
    delta_pct = round((delta_total / total_comp) * 100, 2) if total_comp else 0

    largest_gap_week = min(weekly_summary, key=lambda row: row["delta_distinct_users"]) if weekly_summary else None
    top_spike = spike_analysis["rows"][:3]
    top_missing = missing_activities[:5]
    top_new = new_activities[:5]

    concentration_text = (
        f"The top three Week 2 activities explain {spike_analysis['explained_gap_top_three_pct']}% of the observed week-two user gap."
        if spike_analysis["rows"]
        else "No Week 2 spike-driver rows were found for the selected range."
    )

    lines = [
        "Executive Summary",
        f"Across contract weeks {start_week}-{end_week}, SkillSoft distinct-user volume in {analysis_year} is {total_curr:,} versus {total_comp:,} in {comparison_year}, a delta of {delta_total:+,} ({delta_pct:+.2f}%).",
    ]

    if largest_gap_week:
        lines.append(
            f"The deepest same-week user shortfall is contract week {largest_gap_week['contract_week']}, where {analysis_year} trails {comparison_year} by {largest_gap_week['delta_distinct_users']:+,} users."
        )

    lines.append(concentration_text)

    if top_spike:
        top_spike_text = ", ".join(
            f"{row['activity_name']} ({row['activity_code']}) [{row[f'{comparison_year}_users']} vs {row[f'{analysis_year}_users']}]"
            for row in top_spike
        )
        lines.append(f"The biggest 2025 Week 2 spike drivers were {top_spike_text}.")

    if top_missing:
        missing_text = ", ".join(
            f"{row['activity_name']} ({row['activity_code']}) [{row['comparison_year_users']} users in {comparison_year}]"
            for row in top_missing[:3]
        )
        lines.append(f"Activities taken last year but absent or materially down this year include {missing_text}.")

    if top_new:
        new_text = ", ".join(
            f"{row['activity_name']} ({row['activity_code']}) [{row['current_year_users']} users in {analysis_year}]"
            for row in top_new[:3]
        )
        lines.append(f"Replacement activity exists but is not fully offsetting the prior-year mix; notable {analysis_year} additions include {new_text}.")
    else:
        lines.append(f"There is little evidence of replacement SkillSoft activity in {analysis_year}; the pattern looks more like lower overall engagement than a portfolio swap.")

    lines.append(
        "At a pattern level, the week-by-week profile should be interpreted as campaign-sensitive if one or two weeks dominate the gap; otherwise it reflects a broader baseline usage decline."
    )
    return "\n\n".join(lines)


def run_skillsoft_evaluation(
    run_sql_query,
    analysis_year,
    comparison_year,
    start_week,
    end_week,
    drilldown_week,
    analysis_contract_start,
    comparison_contract_start,
    top_n=10,
):
    analysis_start = analysis_contract_start
    analysis_end = analysis_contract_start + timedelta(days=end_week * 7)
    comparison_start = comparison_contract_start
    comparison_end = comparison_contract_start + timedelta(days=end_week * 7)

    weekly_analysis_sql = build_skillsoft_weekly_usage_query(
        analysis_start, analysis_end, analysis_contract_start, analysis_year, start_week, end_week
    )
    weekly_comparison_sql = build_skillsoft_weekly_usage_query(
        comparison_start, comparison_end, comparison_contract_start, comparison_year, start_week, end_week
    )
    top_analysis_sql = build_skillsoft_top_drivers_query(
        analysis_start, analysis_end, analysis_contract_start, analysis_year, start_week, end_week, top_n
    )
    top_comparison_sql = build_skillsoft_top_drivers_query(
        comparison_start, comparison_end, comparison_contract_start, comparison_year, start_week, end_week, top_n
    )

    analysis_rows = run_sql_query(weekly_analysis_sql)["rows"]
    comparison_rows = run_sql_query(weekly_comparison_sql)["rows"]
    top_analysis_rows = run_sql_query(top_analysis_sql)["rows"]
    top_comparison_rows = run_sql_query(top_comparison_sql)["rows"]

    drilldown_comp_start, drilldown_comp_end = get_week_date_range(comparison_contract_start, drilldown_week)
    drilldown_curr_start, drilldown_curr_end = get_week_date_range(analysis_contract_start, drilldown_week)
    year_pair_sql = build_skillsoft_year_pair_activity_query(
        drilldown_comp_start, drilldown_comp_end, drilldown_curr_start, drilldown_curr_end
    )
    year_pair_rows = run_sql_query(year_pair_sql)["rows"]

    weekly_summary = summarize_weekly_comparison(comparison_rows, analysis_rows, start_week, end_week)
    comp_drivers_by_week = group_rows_by_week(top_comparison_rows)
    curr_drivers_by_week = group_rows_by_week(top_analysis_rows)
    spike_analysis = build_spike_analysis(comp_drivers_by_week, curr_drivers_by_week, comparison_year, analysis_year)

    report = {
        "weekly_summary": weekly_summary,
        "top_drivers_by_week": {
            comparison_year: top_comparison_rows,
            analysis_year: top_analysis_rows,
        },
        "missing_activities": [
            row for row in year_pair_rows if safe_int(row["comparison_year_users"]) > 0 and safe_int(row["current_year_users"]) == 0
        ],
        "new_activities": [
            row for row in year_pair_rows if safe_int(row["comparison_year_users"]) == 0 and safe_int(row["current_year_users"]) > 0
        ],
        "spike_analysis": spike_analysis,
        "narrative_summary": "",
        "sql": {
            "weekly_analysis": weekly_analysis_sql,
            "weekly_comparison": weekly_comparison_sql,
            "top_analysis": top_analysis_sql,
            "top_comparison": top_comparison_sql,
            "year_pair_activity_comparison": year_pair_sql,
        },
        "analysis_year": analysis_year,
        "comparison_year": comparison_year,
    }
    report["narrative_summary"] = build_narrative_summary(
        report, analysis_year, comparison_year, start_week, end_week
    )
    return report


def sql_literal(value):
    return value.replace("'", "''")


def build_lms_behavior_base_cte(start_date, end_date, division=None, department=None):
    start_text = sql_date(start_date)
    end_exclusive = end_date + timedelta(days=1)
    end_text = sql_date(end_exclusive)
    filters = [
        "p.PersonNumber NOT LIKE 'EXT-%'",
        f"(p.StartDate IS NULL OR p.StartDate < CAST('{end_text}' AS datetime))",
        f"(p.EndDate IS NULL OR p.EndDate >= CAST('{start_text}' AS datetime))",
        f"(p.Active = 1 OR p.StatusCode IN (5, 6) OR p.EndDate IS NULL OR p.EndDate >= CAST('{start_text}' AS datetime))",
    ]

    if division:
        filters.append(f"COALESCE(po.Text3, '(Unspecified)') = N'{sql_literal(division)}'")
    if department:
        filters.append(f"COALESCE(po.Text5, '(Unspecified)') = N'{sql_literal(department)}'")

    where_clause = "\n      AND ".join(filters)

    return f"""
WITH audience AS (
    SELECT DISTINCT
        p.PersonPK,
        p.PersonNumber,
        COALESCE(NULLIF(p.FullName, ''), CONCAT(p.FirstName, ' ', p.LastName), p.PersonNumber) AS FullName,
        COALESCE(po.Text3, '(Unspecified)') AS Division,
        COALESCE(po.Text5, '(Unspecified)') AS Department,
        de.DimEmployeeID
    FROM dbo.Person p
    LEFT JOIN dbo.PersonOptional1 po
        ON po.PersonFK = p.PersonPK
    LEFT JOIN Analytics.DimEmployee de
        ON de.SourceId = p.PersonPK
       AND (de.IsCurrent = 1 OR de.IsCurrent IS NULL)
    WHERE {where_clause}
),
login_events AS (
    SELECT
        a.PersonPK,
        a.Division,
        a.Department,
        CAST(ulh.LoginDate AS datetime) AS EventDateTime,
        CAST(ulh.LoginDate AS date) AS EventDate,
        DATEPART(HOUR, ulh.LoginDate) AS EventHour,
        'Login' AS EventType
    FROM dbo.USERLOGINHISTORY ulh
    INNER JOIN audience a
        ON a.PersonPK = ulh.PersonFK
    WHERE ulh.LoginDate >= CAST('{start_text}' AS datetime)
      AND ulh.LoginDate < CAST('{end_text}' AS datetime)
),
attempt_base AS (
    SELECT
        a.PersonPK,
        a.Division,
        a.Department,
        faa.AttemptSourceId,
        faa.ElapsedSeconds,
        faa.ElapsedSecondsInHours,
        faa.StartDate,
        faa.EndDate,
        faa.CompletionStatus,
        faa.CompletionStatusValue,
        da.ActivityCode,
        da.ActivityName,
        da.ActivityType,
        da.ActivityPrimaryDomain
    FROM Analytics.FactActivityAttempt faa
    INNER JOIN Analytics.DimActivity da
        ON da.DimActivityId = faa.DimActivityId
    INNER JOIN audience a
        ON a.PersonPK = faa.EmployeeSourceId
    WHERE (
            (faa.StartDate >= CAST('{start_text}' AS datetime) AND faa.StartDate < CAST('{end_text}' AS datetime))
         OR (faa.EndDate >= CAST('{start_text}' AS datetime) AND faa.EndDate < CAST('{end_text}' AS datetime))
    )
),
launch_events AS (
    SELECT
        PersonPK,
        Division,
        Department,
        AttemptSourceId,
        ActivityCode,
        ActivityName,
        ActivityType,
        ActivityPrimaryDomain,
        CAST(StartDate AS datetime) AS EventDateTime,
        CAST(StartDate AS date) AS EventDate,
        DATEPART(HOUR, StartDate) AS EventHour,
        'Launch' AS EventType
    FROM attempt_base
    WHERE StartDate >= CAST('{start_text}' AS datetime)
      AND StartDate < CAST('{end_text}' AS datetime)
),
completion_events AS (
    SELECT
        PersonPK,
        Division,
        Department,
        AttemptSourceId,
        ActivityCode,
        ActivityName,
        ActivityType,
        ActivityPrimaryDomain,
        CAST(EndDate AS datetime) AS EventDateTime,
        CAST(EndDate AS date) AS EventDate,
        DATEPART(HOUR, EndDate) AS EventHour,
        'Completion' AS EventType,
        ElapsedSeconds,
        ElapsedSecondsInHours
    FROM attempt_base
    WHERE EndDate >= CAST('{start_text}' AS datetime)
      AND EndDate < CAST('{end_text}' AS datetime)
      AND (CompletionStatus = 'Completed' OR CompletionStatusValue = 1)
),
all_events AS (
    SELECT PersonPK, Division, Department, EventDateTime, EventDate, EventHour, EventType
    FROM login_events
    UNION ALL
    SELECT PersonPK, Division, Department, EventDateTime, EventDate, EventHour, EventType
    FROM launch_events
    UNION ALL
    SELECT PersonPK, Division, Department, EventDateTime, EventDate, EventHour, EventType
    FROM completion_events
)
""".strip()


def build_lms_behavior_kpi_query(start_date, end_date, division=None, department=None):
    base_cte = build_lms_behavior_base_cte(start_date, end_date, division, department)
    days = max((end_date - start_date).days + 1, 1)
    return f"""
{base_cte}
,
audience_rollup AS (
    SELECT COUNT(DISTINCT PersonPK) AS AudienceUsers
    FROM audience
),
login_rollup AS (
    SELECT COUNT(*) AS TotalLogins, COUNT(DISTINCT PersonPK) AS UsersWithLogin
    FROM login_events
),
launch_rollup AS (
    SELECT COUNT(*) AS TotalLaunches, COUNT(DISTINCT PersonPK) AS UsersWithLaunch
    FROM launch_events
),
completion_rollup AS (
    SELECT
        COUNT(*) AS TotalCompletions,
        COUNT(DISTINCT PersonPK) AS UsersWithCompletion,
        CAST(AVG(CASE WHEN ElapsedSecondsInHours IS NOT NULL AND ElapsedSecondsInHours > 0 THEN ElapsedSecondsInHours END) AS decimal(12,2)) AS AvgCompletionHours
    FROM completion_events
)
SELECT
    aud.AudienceUsers,
    lr.UsersWithLogin,
    lr.UsersWithLogin AS UniqueLogins,
    ar.UsersWithLaunch,
    cr.UsersWithCompletion,
    lr.TotalLogins,
    ar.TotalLaunches,
    cr.TotalCompletions,
    CAST(lr.TotalLogins * 1.0 / {days} AS decimal(12,2)) AS AvgLoginsPerDay,
    CAST(ar.TotalLaunches * 1.0 / {days} AS decimal(12,2)) AS AvgLaunchesPerDay,
    CAST(cr.TotalCompletions * 1.0 / {days} AS decimal(12,2)) AS AvgCompletionsPerDay,
    CAST(ar.TotalLaunches * 1.0 / NULLIF(ar.UsersWithLaunch, 0) AS decimal(12,2)) AS AvgLaunchesPerLauncher,
    CAST(cr.TotalCompletions * 1.0 / NULLIF(cr.UsersWithCompletion, 0) AS decimal(12,2)) AS AvgCompletionsPerCompleter,
    cr.AvgCompletionHours
FROM audience_rollup aud
CROSS JOIN login_rollup lr
CROSS JOIN launch_rollup ar
CROSS JOIN completion_rollup cr;
""".strip()


def build_lms_behavior_hourly_query(start_date, end_date, division=None, department=None):
    base_cte = build_lms_behavior_base_cte(start_date, end_date, division, department)
    return f"""
{base_cte}
SELECT
    EventHour,
    EventType,
    COUNT(*) AS EventCount,
    COUNT(DISTINCT PersonPK) AS DistinctUsers
FROM all_events
GROUP BY EventHour, EventType
ORDER BY EventHour, EventType;
""".strip()


def build_lms_behavior_user_day_query(start_date, end_date, division=None, department=None):
    base_cte = build_lms_behavior_base_cte(start_date, end_date, division, department)
    return f"""
{base_cte},
user_day AS (
    SELECT
        PersonPK,
        EventDate,
        MIN(EventDateTime) AS FirstSeenAt,
        MAX(EventDateTime) AS LastSeenAt,
        SUM(CASE WHEN EventType = 'Login' THEN 1 ELSE 0 END) AS LoginEvents,
        SUM(CASE WHEN EventType = 'Launch' THEN 1 ELSE 0 END) AS LaunchEvents,
        SUM(CASE WHEN EventType = 'Completion' THEN 1 ELSE 0 END) AS CompletionEvents
    FROM all_events
    GROUP BY PersonPK, EventDate
)
SELECT
    COUNT(*) AS ActiveUserDays,
    COUNT(DISTINCT PersonPK) AS UsersRepresented,
    CAST(AVG(CAST(LoginEvents AS decimal(12,2))) AS decimal(12,2)) AS AvgLoginsPerActiveDay,
    CAST(AVG(CAST(LaunchEvents AS decimal(12,2))) AS decimal(12,2)) AS AvgLaunchesPerActiveDay,
    CAST(AVG(CAST(CompletionEvents AS decimal(12,2))) AS decimal(12,2)) AS AvgCompletionsPerActiveDay,
    CAST(AVG(CAST(DATEPART(HOUR, FirstSeenAt) + DATEPART(MINUTE, FirstSeenAt) / 60.0 AS decimal(12,2))) AS decimal(12,2)) AS AvgFirstSeenHour,
    CAST(AVG(CAST(DATEPART(HOUR, LastSeenAt) + DATEPART(MINUTE, LastSeenAt) / 60.0 AS decimal(12,2))) AS decimal(12,2)) AS AvgLastSeenHour,
    CAST(AVG(CAST(DATEDIFF(MINUTE, FirstSeenAt, LastSeenAt) AS decimal(12,2))) AS decimal(12,2)) AS AvgSpanMinutes,
    MAX(DATEDIFF(MINUTE, FirstSeenAt, LastSeenAt)) AS MaxSpanMinutes
FROM user_day;
""".strip()


def build_lms_behavior_top_activity_query(start_date, end_date, division=None, department=None):
    base_cte = build_lms_behavior_base_cte(start_date, end_date, division, department)
    days = max((end_date - start_date).days + 1, 1)
    return f"""
{base_cte},
launch_rollup AS (
    SELECT
        ActivityCode,
        ActivityName,
        ActivityType,
        ActivityPrimaryDomain,
        COUNT(*) AS Launches,
        COUNT(DISTINCT PersonPK) AS UniqueLaunchers,
        MIN(EventDateTime) AS FirstLaunchAt,
        MAX(EventDateTime) AS LastLaunchAt
    FROM launch_events
    GROUP BY ActivityCode, ActivityName, ActivityType, ActivityPrimaryDomain
),
completion_rollup AS (
    SELECT
        ActivityCode,
        ActivityName,
        COUNT(*) AS Completions,
        COUNT(DISTINCT PersonPK) AS UniqueCompleters,
        CAST(AVG(CASE WHEN ElapsedSecondsInHours IS NOT NULL AND ElapsedSecondsInHours > 0 THEN ElapsedSecondsInHours END) AS decimal(12,2)) AS AvgCompletionHours,
        MIN(EventDateTime) AS FirstCompletionAt,
        MAX(EventDateTime) AS LastCompletionAt
    FROM completion_events
    GROUP BY ActivityCode, ActivityName
)
SELECT TOP 40
    COALESCE(l.ActivityCode, c.ActivityCode) AS ActivityCode,
    COALESCE(l.ActivityName, c.ActivityName) AS ActivityName,
    l.ActivityType,
    l.ActivityPrimaryDomain,
    ISNULL(l.Launches, 0) AS Launches,
    ISNULL(l.UniqueLaunchers, 0) AS UniqueLaunchers,
    CAST(ISNULL(l.Launches, 0) * 1.0 / {days} AS decimal(12,2)) AS AvgLaunchesPerDay,
    l.FirstLaunchAt,
    l.LastLaunchAt,
    ISNULL(c.Completions, 0) AS Completions,
    ISNULL(c.UniqueCompleters, 0) AS UniqueCompleters,
    c.AvgCompletionHours,
    c.FirstCompletionAt,
    c.LastCompletionAt
FROM launch_rollup l
FULL OUTER JOIN completion_rollup c
    ON c.ActivityCode = l.ActivityCode
ORDER BY ISNULL(l.UniqueLaunchers, 0) DESC, ISNULL(c.UniqueCompleters, 0) DESC, COALESCE(l.ActivityCode, c.ActivityCode);
""".strip()


def build_lms_behavior_org_query(start_date, end_date, division=None, department=None):
    base_cte = build_lms_behavior_base_cte(start_date, end_date, division, department)
    return f"""
{base_cte},
audience_rollup AS (
    SELECT
        Division,
        Department,
        COUNT(DISTINCT PersonPK) AS AudienceUsers
    FROM audience
    GROUP BY Division, Department
),
login_rollup AS (
    SELECT
        Division,
        Department,
        COUNT(*) AS LoginEvents,
        COUNT(DISTINCT PersonPK) AS UsersLoggedIn
    FROM login_events
    GROUP BY Division, Department
),
launch_rollup AS (
    SELECT
        Division,
        Department,
        COUNT(*) AS LaunchEvents,
        COUNT(DISTINCT PersonPK) AS UsersLaunched
    FROM launch_events
    GROUP BY Division, Department
),
completion_rollup AS (
    SELECT
        Division,
        Department,
        COUNT(*) AS CompletionEvents,
        COUNT(DISTINCT PersonPK) AS UsersCompleted
    FROM completion_events
    GROUP BY Division, Department
)
SELECT TOP 40
    ar.Division,
    ar.Department,
    ar.AudienceUsers,
    ISNULL(lr.UsersLoggedIn, 0) AS UsersLoggedIn,
    ISNULL(lar.UsersLaunched, 0) AS UsersLaunched,
    ISNULL(cr.UsersCompleted, 0) AS UsersCompleted,
    ISNULL(lr.LoginEvents, 0) AS LoginEvents,
    ISNULL(lar.LaunchEvents, 0) AS LaunchEvents,
    ISNULL(cr.CompletionEvents, 0) AS CompletionEvents
FROM audience_rollup ar
LEFT JOIN login_rollup lr
    ON lr.Division = ar.Division
   AND lr.Department = ar.Department
LEFT JOIN launch_rollup lar
    ON lar.Division = ar.Division
   AND lar.Department = ar.Department
LEFT JOIN completion_rollup cr
    ON cr.Division = ar.Division
   AND cr.Department = ar.Department
ORDER BY ISNULL(lar.LaunchEvents, 0) DESC, ISNULL(lar.UsersLaunched, 0) DESC, ar.Division, ar.Department;
""".strip()


def build_lms_behavior_due_query(start_date, end_date, division=None, department=None):
    base_cte = build_lms_behavior_base_cte(start_date, end_date, division, department)
    start_text = sql_date(start_date)
    end_exclusive = end_date + timedelta(days=1)
    end_text = sql_date(end_exclusive)
    return f"""
{base_cte},
due_events AS (
    SELECT
        a.PersonPK,
        a.Division,
        a.Department,
        CAST(fde.DueDate AS date) AS DueDate,
        CONVERT(char(7), fde.DueDate, 126) AS MonthKey,
        fde.DimRequirementStatusId,
        fde.OverdueCount,
        fde.EndDate
    FROM Analytics.FactActivityDueException fde
    INNER JOIN audience a
        ON a.DimEmployeeID = fde.DimEmployeeId
    WHERE fde.DueDate >= CAST('{start_text}' AS datetime)
      AND fde.DueDate < CAST('{end_text}' AS datetime)
)
SELECT
    MonthKey,
    COUNT(*) AS DueRows,
    COUNT(DISTINCT PersonPK) AS UsersWithDueItems,
    SUM(CASE WHEN DimRequirementStatusId = 2 OR EndDate IS NOT NULL THEN 1 ELSE 0 END) AS CompletedRows,
    SUM(CASE WHEN DimRequirementStatusId = 3 OR ISNULL(OverdueCount, 0) > 0 THEN 1 ELSE 0 END) AS OverdueRows,
    SUM(CASE WHEN DimRequirementStatusId IN (1, 2, 3) THEN 1 ELSE 0 END) AS OpenOrScoredRows
FROM due_events
GROUP BY MonthKey
ORDER BY MonthKey;
""".strip()


def build_lms_behavior_activity_mix_query(start_date, end_date, division=None, department=None):
    base_cte = build_lms_behavior_base_cte(start_date, end_date, division, department)
    start_text = sql_date(start_date)
    end_exclusive = end_date + timedelta(days=1)
    end_text = sql_date(end_exclusive)
    return f"""
{base_cte},
launch_rollup AS (
    SELECT
        ActivityCode,
        ActivityName,
        ActivityType,
        ActivityPrimaryDomain,
        COUNT(*) AS Launches,
        COUNT(DISTINCT PersonPK) AS UniqueLaunchers
    FROM launch_events
    GROUP BY ActivityCode, ActivityName, ActivityType, ActivityPrimaryDomain
),
completion_rollup AS (
    SELECT
        ActivityCode,
        ActivityName,
        COUNT(*) AS Completions,
        COUNT(DISTINCT PersonPK) AS UniqueCompleters
    FROM completion_events
    GROUP BY ActivityCode, ActivityName
),
due_rollup AS (
    SELECT
        da.ActivityCode,
        da.ActivityName,
        COUNT(*) AS DueRows,
        COUNT(DISTINCT a.PersonPK) AS DueUsers,
        SUM(CASE WHEN fde.DimRequirementStatusId = 2 OR fde.EndDate IS NOT NULL THEN 1 ELSE 0 END) AS DueCompletedRows,
        SUM(CASE WHEN fde.DimRequirementStatusId = 3 OR ISNULL(fde.OverdueCount, 0) > 0 THEN 1 ELSE 0 END) AS DueOverdueRows
    FROM Analytics.FactActivityDueException fde
    INNER JOIN audience a
        ON a.DimEmployeeID = fde.DimEmployeeId
    INNER JOIN Analytics.DimActivity da
        ON da.DimActivityId = fde.DimActivityId
    WHERE fde.DueDate >= CAST('{start_text}' AS datetime)
      AND fde.DueDate < CAST('{end_text}' AS datetime)
    GROUP BY da.ActivityCode, da.ActivityName
)
SELECT TOP 50
    COALESCE(l.ActivityCode, c.ActivityCode, d.ActivityCode) AS ActivityCode,
    COALESCE(l.ActivityName, c.ActivityName, d.ActivityName) AS ActivityName,
    l.ActivityType,
    l.ActivityPrimaryDomain,
    ISNULL(l.Launches, 0) AS Launches,
    ISNULL(l.UniqueLaunchers, 0) AS UniqueLaunchers,
    ISNULL(c.Completions, 0) AS Completions,
    ISNULL(c.UniqueCompleters, 0) AS UniqueCompleters,
    ISNULL(d.DueRows, 0) AS DueRows,
    ISNULL(d.DueUsers, 0) AS DueUsers,
    ISNULL(d.DueCompletedRows, 0) AS DueCompletedRows,
    ISNULL(d.DueOverdueRows, 0) AS DueOverdueRows,
    CAST(ISNULL(d.DueUsers, 0) * 1.0 / NULLIF(ISNULL(l.UniqueLaunchers, 0), 0) AS decimal(12,2)) AS DueUserToLauncherRatio,
    CAST(ISNULL(l.UniqueLaunchers, 0) * 1.0 / NULLIF(ISNULL(d.DueUsers, 0), 0) AS decimal(12,2)) AS LaunchersPerDueUser,
    CASE
        WHEN ISNULL(d.DueUsers, 0) >= 100 AND ISNULL(d.DueUsers, 0) >= ISNULL(l.UniqueLaunchers, 0) * 0.8 THEN 'Likely assignment-driven'
        WHEN ISNULL(d.DueUsers, 0) >= 25 AND ISNULL(d.DueUsers, 0) >= ISNULL(l.UniqueLaunchers, 0) * 0.3 THEN 'Mixed'
        WHEN ISNULL(d.DueUsers, 0) > 0 THEN 'Light assignment signal'
        ELSE 'Likely voluntary / organic'
    END AS AssignmentSignal
FROM launch_rollup l
FULL OUTER JOIN completion_rollup c
    ON c.ActivityCode = l.ActivityCode
FULL OUTER JOIN due_rollup d
    ON d.ActivityCode = COALESCE(l.ActivityCode, c.ActivityCode)
ORDER BY
    CASE
        WHEN ISNULL(d.DueUsers, 0) >= 100 AND ISNULL(d.DueUsers, 0) >= ISNULL(l.UniqueLaunchers, 0) * 0.8 THEN 0
        WHEN ISNULL(d.DueUsers, 0) >= 25 AND ISNULL(d.DueUsers, 0) >= ISNULL(l.UniqueLaunchers, 0) * 0.3 THEN 1
        WHEN ISNULL(d.DueUsers, 0) > 0 THEN 2
        ELSE 3
    END,
    ISNULL(l.UniqueLaunchers, 0) DESC,
    COALESCE(l.ActivityCode, c.ActivityCode, d.ActivityCode);
""".strip()


def build_lms_behavior_weekly_burst_query(start_date, end_date, division=None, department=None):
    base_cte = build_lms_behavior_base_cte(start_date, end_date, division, department)
    start_text = sql_date(start_date)
    end_exclusive = end_date + timedelta(days=1)
    end_text = sql_date(end_exclusive)
    return f"""
{base_cte},
launch_weekly AS (
    SELECT
        ActivityCode,
        ActivityName,
        DATEADD(DAY, 1 - DATEPART(WEEKDAY, EventDate), CAST(EventDate AS date)) AS WeekStart,
        COUNT(*) AS Launches,
        COUNT(DISTINCT PersonPK) AS UniqueLaunchers
    FROM launch_events
    GROUP BY ActivityCode, ActivityName, DATEADD(DAY, 1 - DATEPART(WEEKDAY, EventDate), CAST(EventDate AS date))
)
SELECT TOP 80
    l.ActivityCode,
    l.ActivityName,
    l.WeekStart,
    l.Launches,
    l.UniqueLaunchers,
    ISNULL(d.DueRowsNext28Days, 0) AS DueRowsNext28Days,
    ISNULL(d.DueUsersNext28Days, 0) AS DueUsersNext28Days,
    CAST(ISNULL(d.DueUsersNext28Days, 0) * 1.0 / NULLIF(l.UniqueLaunchers, 0) AS decimal(12,2)) AS DueUserToLauncherRatio,
    CASE
        WHEN ISNULL(d.DueUsersNext28Days, 0) >= 100 AND ISNULL(d.DueUsersNext28Days, 0) >= l.UniqueLaunchers * 0.8 THEN 'Burst aligns with 28-day assignment wave'
        WHEN ISNULL(d.DueUsersNext28Days, 0) >= 25 AND ISNULL(d.DueUsersNext28Days, 0) >= l.UniqueLaunchers * 0.3 THEN 'Burst has mixed assignment signal'
        ELSE 'Burst looks more organic'
    END AS BurstSignal
FROM launch_weekly l
OUTER APPLY (
    SELECT
        COUNT(*) AS DueRowsNext28Days,
        COUNT(DISTINCT a.PersonPK) AS DueUsersNext28Days
    FROM Analytics.FactActivityDueException fde
    INNER JOIN audience a
        ON a.DimEmployeeID = fde.DimEmployeeId
    INNER JOIN Analytics.DimActivity da
        ON da.DimActivityId = fde.DimActivityId
    WHERE da.ActivityCode = l.ActivityCode
      AND fde.DueDate >= CAST(l.WeekStart AS datetime)
      AND fde.DueDate < DATEADD(DAY, 28, CAST(l.WeekStart AS datetime))
      AND fde.DueDate >= CAST('{start_text}' AS datetime)
      AND fde.DueDate < DATEADD(DAY, 28, CAST('{end_text}' AS datetime))
) d
ORDER BY l.UniqueLaunchers DESC, l.WeekStart DESC, l.ActivityCode;
""".strip()


def format_clock_hour(value):
    if value in (None, ""):
        return "n/a"
    numeric = float(value)
    total_minutes = int(round(numeric * 60))
    hours = (total_minutes // 60) % 24
    minutes = total_minutes % 60
    suffix = "AM" if hours < 12 else "PM"
    display_hour = hours % 12 or 12
    return f"{display_hour}:{minutes:02d} {suffix}"


def summarize_lms_behavior(report, start_date, end_date, division, department):
    kpi = report["kpis"][0] if report["kpis"] else {}
    user_day = report["user_day"][0] if report["user_day"] else {}
    top_activity = report["top_activities"][0] if report["top_activities"] else {}
    due_rows = report["due_pressure"]
    activity_mix = report["activity_mix"][0] if report.get("activity_mix") else {}
    assignment_driven_count = sum(1 for row in report.get("activity_mix", []) if row.get("AssignmentSignal") == "Likely assignment-driven")
    top_hour_by_type = {}
    for row in report["hourly_rhythm"]:
        event_type = row.get("EventType")
        current = top_hour_by_type.get(event_type)
        if current is None or safe_int(row.get("EventCount")) > safe_int(current.get("EventCount")):
            top_hour_by_type[event_type] = row

    lines = [
        f"Learner activity window: {start_date.isoformat()} through {end_date.isoformat()}."
    ]
    if division:
        lines.append(f"Division filter: {division}.")
    if department:
        lines.append(f"Department filter: {department}.")

    lines.append(
        f"The audience includes {safe_int(kpi.get('AudienceUsers')):,} users. "
        f"{safe_int(kpi.get('UsersWithLogin')):,} logged in, "
        f"{safe_int(kpi.get('UsersWithLaunch')):,} launched training, and "
        f"{safe_int(kpi.get('UsersWithCompletion')):,} completed at least one activity."
    )
    lines.append(
        f"Across the window, learners averaged {safe_float(kpi.get('AvgLoginsPerDay')):.2f} logins, "
        f"{safe_float(kpi.get('AvgLaunchesPerDay')):.2f} launches, and "
        f"{safe_float(kpi.get('AvgCompletionsPerDay')):.2f} completions per calendar day."
    )
    lines.append(
        f"On active user-days, the average pattern was {safe_float(user_day.get('AvgLoginsPerActiveDay')):.2f} logins, "
        f"{safe_float(user_day.get('AvgLaunchesPerActiveDay')):.2f} launches, and "
        f"{safe_float(user_day.get('AvgCompletionsPerActiveDay')):.2f} completions. "
        f"Users first appear around {format_clock_hour(user_day.get('AvgFirstSeenHour'))} and last appear around {format_clock_hour(user_day.get('AvgLastSeenHour'))}, "
        f"with an average observed span of {safe_float(user_day.get('AvgSpanMinutes')):.0f} minutes."
    )
    if top_activity:
        lines.append(
            f"The busiest activity in this slice was {top_activity.get('ActivityCode') or '(no code)'} "
            f"({top_activity.get('ActivityName') or 'Unnamed Activity'}), with "
            f"{safe_int(top_activity.get('Launches')):,} launches and "
            f"{safe_int(top_activity.get('Completions')):,} completions."
        )
    if activity_mix:
        lines.append(
            f"Assignment-pressure read: {assignment_driven_count} of the top {len(report.get('activity_mix', []))} activities look assignment-driven. "
            f"The strongest current signal is {activity_mix.get('ActivityCode') or '(no code)'} with "
            f"{safe_int(activity_mix.get('DueUsers')):,} due users against "
            f"{safe_int(activity_mix.get('UniqueLaunchers')):,} launchers "
            f"({activity_mix.get('AssignmentSignal')})."
        )
    for event_type in ("Login", "Launch", "Completion"):
        row = top_hour_by_type.get(event_type)
        if row:
            lines.append(
                f"Peak {event_type.lower()} hour: {int(row.get('EventHour')):02d}:00 with "
                f"{safe_int(row.get('EventCount')):,} events across "
                f"{safe_int(row.get('DistinctUsers')):,} users."
            )
    if due_rows:
        overdue_total = sum(safe_int(row.get("OverdueRows")) for row in due_rows)
        due_total = sum(safe_int(row.get("DueRows")) for row in due_rows)
        lines.append(
            f"Within the same window there were {due_total:,} due-item rows and {overdue_total:,} overdue rows, "
            "which helps compare organic learner behavior with compliance pressure."
        )
    return "\n\n".join(lines)


def run_lms_behavior_dashboard(run_sql_query, start_date, end_date, division=None, department=None):
    queries = {
        "kpis": build_lms_behavior_kpi_query(start_date, end_date, division, department),
        "hourly_rhythm": build_lms_behavior_hourly_query(start_date, end_date, division, department),
        "user_day": build_lms_behavior_user_day_query(start_date, end_date, division, department),
        "top_activities": build_lms_behavior_top_activity_query(start_date, end_date, division, department),
        "activity_mix": build_lms_behavior_activity_mix_query(start_date, end_date, division, department),
        "weekly_bursts": build_lms_behavior_weekly_burst_query(start_date, end_date, division, department),
        "org_breakdown": build_lms_behavior_org_query(start_date, end_date, division, department),
        "due_pressure": build_lms_behavior_due_query(start_date, end_date, division, department),
    }

    report = {}
    for key, sql in queries.items():
        report[key] = run_sql_query(sql)["rows"]

    report["sql"] = queries
    report["start_date"] = start_date.isoformat()
    report["end_date"] = end_date.isoformat()
    report["division"] = division or ""
    report["department"] = department or ""
    report["narrative_summary"] = summarize_lms_behavior(report, start_date, end_date, division, department)
    return report


def open_analysis_tools_window(parent, run_sql_query, palette):
    if not hasattr(parent, "_analysis_windows"):
        parent._analysis_windows = []

    window = tk.Toplevel(parent)
    window.title("Analysis Tools")
    window.transient(parent)
    window.grab_set()
    window.configure(bg=palette["panel"])
    window.geometry("380x300")
    parent._analysis_windows.append(window)

    def _release_menu():
        try:
            window.grab_release()
        except tk.TclError:
            pass
        if hasattr(parent, "_analysis_windows") and window in parent._analysis_windows:
            parent._analysis_windows.remove(window)
        if window.winfo_exists():
            window.destroy()

    window.protocol("WM_DELETE_WINDOW", _release_menu)

    tk.Label(
        window,
        text="Analysis Tools",
        bg=palette["panel"],
        fg="white",
        font=("Segoe UI Semibold", 16),
    ).pack(anchor="w", padx=16, pady=(16, 4))

    tk.Label(
        window,
        text="Use TBL_TMX_ACTIVITY / Analytics.DimActivity / Analytics.FactActivityAttempt as the primary sources because those are the known activity metadata and attempt-reporting paths in this environment.",
        wraplength=320,
        justify="left",
        bg=palette["panel"],
        fg="#d7e6f0",
        font=("Segoe UI", 9),
    ).pack(anchor="w", padx=16)

    listbox = tk.Listbox(
        window,
        exportselection=False,
        bg=palette["panel_alt"],
        fg="white",
        selectbackground=palette["accent"],
        selectforeground="white",
        font=("Segoe UI", 11),
        relief="flat",
        highlightthickness=0,
    )
    listbox.pack(fill="both", expand=True, padx=16, pady=12)
    listbox.insert(tk.END, "SkillSoft Evaluation (2026 vs 2025)")
    listbox.insert(tk.END, "Learner Activity Dashboard")
    listbox.selection_set(0)

    def open_selected():
        if not listbox.curselection():
            return
        selected_label = listbox.get(listbox.curselection()[0])
        _release_menu()
        if selected_label == "Learner Activity Dashboard":
            open_lms_behavior_dashboard(parent, run_sql_query, palette)
            return
        open_skillsoft_evaluation(parent, run_sql_query, palette)

    # Launch immediately when the user picks a tool so the menu behaves like a real launcher.
    listbox.bind("<<ListboxSelect>>", lambda _event: window.after_idle(open_selected))
    listbox.bind("<Double-Button-1>", lambda _event: open_selected())
    listbox.bind("<Return>", lambda _event: open_selected())

    button_row = tk.Frame(window, bg=palette["panel"])
    button_row.pack(fill="x", padx=16, pady=(4, 16))
    tk.Button(
        button_row,
        text="Open",
        command=open_selected,
        bg=palette["accent"],
        fg="white",
        relief="flat",
        padx=12,
        pady=8,
    ).pack(side="right")

    tk.Button(
        button_row,
        text="Close",
        command=_release_menu,
        bg=palette["panel_alt"],
        fg="white",
        relief="flat",
        padx=12,
        pady=8,
    ).pack(side="right", padx=(0, 8))


def open_skillsoft_evaluation(parent, run_sql_query, palette):
    window = SkillSoftEvaluationWindow(parent, run_sql_query, palette)
    if not hasattr(parent, "_analysis_controllers"):
        parent._analysis_controllers = []
    parent._analysis_controllers.append(window)
    window.show()


def open_lms_behavior_dashboard(parent, run_sql_query, palette):
    window = LMSBehaviorDashboardWindow(parent, run_sql_query, palette)
    if not hasattr(parent, "_analysis_controllers"):
        parent._analysis_controllers = []
    parent._analysis_controllers.append(window)
    window.show()


class SkillSoftEvaluationWindow:
    def __init__(self, parent, run_sql_query, palette):
        self.parent = parent
        self.run_sql_query = run_sql_query
        self.palette = palette
        self.report = None
        self.tables = {}
        self.is_running = False

        self.window = tk.Toplevel(parent)
        self.window.title("SkillSoft Evaluation")
        self.window.geometry("1380x900")
        self.window.configure(bg=palette["bg"])
        self.window.protocol("WM_DELETE_WINDOW", self.close)

        today = date.today()
        default_analysis_year = 2026
        default_comparison_year = 2025
        default_analysis_start = DEFAULT_CONTRACT_START_DATES.get(default_analysis_year, date(default_analysis_year, 1, 1))
        default_comparison_start = DEFAULT_CONTRACT_START_DATES.get(default_comparison_year, date(default_comparison_year, 1, 1))
        completed_weeks = max(1, get_contract_week(today, default_analysis_start) - 1)

        self.analysis_year_var = tk.StringVar(value=str(default_analysis_year))
        self.comparison_year_var = tk.StringVar(value=str(default_comparison_year))
        self.analysis_start_var = tk.StringVar(value=default_analysis_start.isoformat())
        self.comparison_start_var = tk.StringVar(value=default_comparison_start.isoformat())
        self.start_week_var = tk.StringVar(value="1")
        self.end_week_var = tk.StringVar(value=str(completed_weeks))
        self.drilldown_week_var = tk.StringVar(value="2")
        self.top_n_var = tk.StringVar(value="10")

    def show(self):
        self._build_ui()

    def close(self):
        if hasattr(self.parent, "_analysis_controllers") and self in self.parent._analysis_controllers:
            self.parent._analysis_controllers.remove(self)
        if self.window.winfo_exists():
            self.window.destroy()

    def _build_ui(self):
        controls = tk.Frame(self.window, bg=self.palette["panel"], padx=14, pady=14)
        controls.pack(fill="x", padx=14, pady=14)

        fields = [
            ("Analysis Year", self.analysis_year_var),
            ("Comparison Year", self.comparison_year_var),
            ("Analysis Start", self.analysis_start_var),
            ("Comparison Start", self.comparison_start_var),
            ("Start Week", self.start_week_var),
            ("End Week", self.end_week_var),
            ("Drilldown Week", self.drilldown_week_var),
            ("Top N", self.top_n_var),
        ]

        for idx, (label, var) in enumerate(fields):
            cell = tk.Frame(controls, bg=self.palette["panel"])
            cell.grid(row=0, column=idx, padx=6, sticky="nsew")
            tk.Label(cell, text=label, bg=self.palette["panel"], fg="white", font=("Segoe UI", 9)).pack(anchor="w")
            tk.Entry(cell, textvariable=var, bg=self.palette["panel_alt"], fg="white", insertbackground="white", relief="flat").pack(fill="x", pady=(4, 0), ipady=5)
            controls.columnconfigure(idx, weight=1)

        button_row = tk.Frame(self.window, bg=self.palette["bg"])
        button_row.pack(fill="x", padx=14)
        tk.Button(button_row, text="Run SkillSoft Evaluation", command=self._run, bg=self.palette["accent"], fg="white", relief="flat", padx=12, pady=8).pack(side="left")
        tk.Button(button_row, text="Export Report", command=self._export_report, bg=self.palette["panel_alt"], fg="white", relief="flat", padx=12, pady=8).pack(side="left", padx=(8, 0))

        self.summary_text = tk.Text(
            self.window,
            height=10,
            wrap="word",
            bg=self.palette["card_alt"],
            fg=self.palette["ink"],
            relief="flat",
            padx=12,
            pady=12,
            font=("Segoe UI", 10),
        )
        self.summary_text.pack(fill="x", padx=14, pady=(12, 8))

        self.notebook = ttk.Notebook(self.window)
        self.notebook.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        self.tables["weekly"] = self._add_table_tab("Weekly Comparison")
        self.tables["drivers_2025"] = self._add_table_tab("Top Drivers 2025")
        self.tables["drivers_2026"] = self._add_table_tab("Top Drivers 2026")
        self.tables["missing"] = self._add_table_tab("Taken Last Year, Not This Year")
        self.tables["new"] = self._add_table_tab("New This Year")
        self.tables["spike"] = self._add_table_tab("Week 2 Spike Analysis")

    def _add_table_tab(self, title):
        frame = tk.Frame(self.notebook, bg=self.palette["card"])
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        tree = ttk.Treeview(frame, show="headings")
        tree.grid(row=0, column=0, sticky="nsew")
        ttk.Scrollbar(frame, orient="vertical", command=tree.yview).grid(row=0, column=1, sticky="ns")
        ttk.Scrollbar(frame, orient="horizontal", command=tree.xview).grid(row=1, column=0, sticky="ew")
        tree.configure(yscrollcommand=lambda first, last, widget=tree: widget.master.grid_slaves(row=0, column=1)[0].set(first, last))
        tree.configure(xscrollcommand=lambda first, last, widget=tree: widget.master.grid_slaves(row=1, column=0)[0].set(first, last))
        self.notebook.add(frame, text=title)
        return tree

    def _run(self):
        try:
            analysis_year = int(self.analysis_year_var.get())
            comparison_year = int(self.comparison_year_var.get())
            start_week = int(self.start_week_var.get())
            end_week = int(self.end_week_var.get())
            drilldown_week = int(self.drilldown_week_var.get())
            top_n = int(self.top_n_var.get())
            analysis_start = parse_iso_date(self.analysis_start_var.get())
            comparison_start = parse_iso_date(self.comparison_start_var.get())
        except ValueError as exc:
            messagebox.showerror("Invalid Input", f"Please correct the analysis inputs.\n\n{exc}")
            return

        self.window.config(cursor="watch")
        self.window.update_idletasks()
        try:
            self.report = run_skillsoft_evaluation(
                self.run_sql_query,
                analysis_year,
                comparison_year,
                start_week,
                end_week,
                drilldown_week,
                analysis_start,
                comparison_start,
                top_n,
            )
            render_skillsoft_report(self)
        except Exception as exc:
            messagebox.showerror("SkillSoft Evaluation Failed", str(exc))
        finally:
            self.window.config(cursor="")

    def _export_report(self):
        if not self.report:
            messagebox.showinfo("No Report", "Run the SkillSoft evaluation first.")
            return

        target_dir = filedialog.askdirectory(title="Choose Export Folder")
        if not target_dir:
            return

        target = Path(target_dir)
        (target / "skillsoft_narrative_summary.txt").write_text(self.report["narrative_summary"], encoding="utf-8")
        analysis_year = self.report["analysis_year"]
        comparison_year = self.report["comparison_year"]
        write_rows_to_csv(target / "weekly_summary.csv", self.report["weekly_summary"])
        write_rows_to_csv(target / f"top_drivers_{comparison_year}.csv", self.report["top_drivers_by_week"][comparison_year])
        write_rows_to_csv(target / f"top_drivers_{analysis_year}.csv", self.report["top_drivers_by_week"][analysis_year])
        write_rows_to_csv(target / "missing_activities.csv", self.report["missing_activities"])
        write_rows_to_csv(target / "new_activities.csv", self.report["new_activities"])
        write_rows_to_csv(target / "spike_analysis.csv", self.report["spike_analysis"]["rows"])
        (target / "skillsoft_sql_queries.txt").write_text(
            "\n\n".join(f"{name}\n{'=' * len(name)}\n{sql}" for name, sql in self.report["sql"].items()),
            encoding="utf-8",
        )
        messagebox.showinfo("Export Complete", f"SkillSoft report exported to:\n{target}")


class LMSBehaviorDashboardWindow:
    def __init__(self, parent, run_sql_query, palette):
        self.parent = parent
        self.run_sql_query = run_sql_query
        self.palette = palette
        self.report = None
        self.tables = {}

        self.window = tk.Toplevel(parent)
        self.window.title("Learner Activity Dashboard")
        self.window.geometry("1420x940")
        self.window.configure(bg=palette["bg"])
        self.window.protocol("WM_DELETE_WINDOW", self.close)

        today = date.today()
        default_start = today - timedelta(days=29)
        self.start_date_var = tk.StringVar(value=default_start.isoformat())
        self.end_date_var = tk.StringVar(value=today.isoformat())
        self.division_var = tk.StringVar(value="")
        self.department_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="Ready.")

    def show(self):
        self._build_ui()

    def close(self):
        if hasattr(self.parent, "_analysis_controllers") and self in self.parent._analysis_controllers:
            self.parent._analysis_controllers.remove(self)
        if self.window.winfo_exists():
            self.window.destroy()

    def _build_ui(self):
        controls = tk.Frame(self.window, bg=self.palette["panel"], padx=14, pady=14)
        controls.pack(fill="x", padx=14, pady=14)

        fields = [
            ("Start Date", self.start_date_var),
            ("End Date", self.end_date_var),
            ("Division", self.division_var),
            ("Department", self.department_var),
        ]

        for idx, (label, var) in enumerate(fields):
            cell = tk.Frame(controls, bg=self.palette["panel"])
            cell.grid(row=0, column=idx, padx=6, sticky="nsew")
            tk.Label(cell, text=label, bg=self.palette["panel"], fg="white", font=("Segoe UI", 9)).pack(anchor="w")
            tk.Entry(cell, textvariable=var, bg=self.palette["panel_alt"], fg="white", insertbackground="white", relief="flat").pack(fill="x", pady=(4, 0), ipady=5)
            controls.columnconfigure(idx, weight=1)

        hint = tk.Label(
            controls,
            text="Filters are optional. Leave Division and Department blank to profile the whole learner population for the date window.",
            bg=self.palette["panel"],
            fg="#d7e6f0",
            font=("Segoe UI", 9),
            wraplength=1180,
            justify="left",
        )
        hint.grid(row=1, column=0, columnspan=4, sticky="w", padx=6, pady=(10, 0))

        button_row = tk.Frame(self.window, bg=self.palette["bg"])
        button_row.pack(fill="x", padx=14)
        self.run_button = tk.Button(button_row, text="Run Dashboard", command=self._run, bg=self.palette["accent"], fg="white", relief="flat", padx=12, pady=8)
        self.run_button.pack(side="left")
        self.export_button = tk.Button(button_row, text="Export Report", command=self._export_report, bg=self.palette["panel_alt"], fg="white", relief="flat", padx=12, pady=8)
        self.export_button.pack(side="left", padx=(8, 0))

        tk.Label(
            button_row,
            textvariable=self.status_var,
            bg=self.palette["bg"],
            fg="#d7e6f0",
            font=("Segoe UI", 9),
        ).pack(side="left", padx=(14, 0))

        self.summary_text = tk.Text(
            self.window,
            height=12,
            wrap="word",
            bg=self.palette["card_alt"],
            fg=self.palette["ink"],
            relief="flat",
            padx=12,
            pady=12,
            font=("Segoe UI", 10),
        )
        self.summary_text.pack(fill="x", padx=14, pady=(12, 8))

        self.notebook = ttk.Notebook(self.window)
        self.notebook.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        self.tables["kpis"] = self._add_table_tab("Executive KPIs")
        self.tables["hourly_rhythm"] = self._add_table_tab("Hourly Rhythm")
        self.tables["user_day"] = self._add_table_tab("Average User-Day")
        self.tables["top_activities"] = self._add_table_tab("Top Activities")
        self.tables["activity_mix"] = self._add_table_tab("Assignment vs Organic")
        self.tables["weekly_bursts"] = self._add_table_tab("Weekly Bursts")
        self.tables["org_breakdown"] = self._add_table_tab("Division / Department")
        self.tables["due_pressure"] = self._add_table_tab("Due Pressure")

    def _add_table_tab(self, title):
        frame = tk.Frame(self.notebook, bg=self.palette["card"])
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        tree = ttk.Treeview(frame, show="headings")
        tree.grid(row=0, column=0, sticky="nsew")
        ttk.Scrollbar(frame, orient="vertical", command=tree.yview).grid(row=0, column=1, sticky="ns")
        ttk.Scrollbar(frame, orient="horizontal", command=tree.xview).grid(row=1, column=0, sticky="ew")
        tree.configure(yscrollcommand=lambda first, last, widget=tree: widget.master.grid_slaves(row=0, column=1)[0].set(first, last))
        tree.configure(xscrollcommand=lambda first, last, widget=tree: widget.master.grid_slaves(row=1, column=0)[0].set(first, last))
        self.notebook.add(frame, text=title)
        return tree

    def _run(self):
        if self.is_running:
            return
        try:
            start_date = parse_iso_date(self.start_date_var.get())
            end_date = parse_iso_date(self.end_date_var.get())
        except ValueError as exc:
            messagebox.showerror("Invalid Input", f"Please correct the dashboard inputs.\n\n{exc}")
            return

        if end_date < start_date:
            messagebox.showerror("Invalid Input", "End Date must be on or after Start Date.")
            return

        division = self.division_var.get().strip() or None
        department = self.department_var.get().strip() or None

        self.is_running = True
        self.run_button.configure(state="disabled")
        self.export_button.configure(state="disabled")
        self.window.config(cursor="watch")
        self.status_var.set("Running dashboard queries... this can take about a minute on larger windows.")
        self.summary_text.delete("1.0", tk.END)
        self.summary_text.insert("1.0", "Running dashboard queries...\n\nThe window stays responsive while the data loads.")

        def worker():
            try:
                report = run_lms_behavior_dashboard(
                    self.run_sql_query,
                    start_date,
                    end_date,
                    division,
                    department,
                )
            except Exception as exc:
                self.window.after(0, lambda error=exc: self._on_run_failed(error))
                return
            self.window.after(0, lambda result=report: self._on_run_complete(result))

        threading.Thread(target=worker, daemon=True).start()

    def _on_run_complete(self, report):
        self.report = report
        self._render_report()
        self.status_var.set("Dashboard loaded.")
        self.run_button.configure(state="normal")
        self.export_button.configure(state="normal")
        self.window.config(cursor="")
        self.is_running = False

    def _on_run_failed(self, exc):
        self.status_var.set("Dashboard failed.")
        self.run_button.configure(state="normal")
        self.export_button.configure(state="normal")
        self.window.config(cursor="")
        self.is_running = False
        messagebox.showerror("Learner Activity Dashboard Failed", str(exc))

    def _render_report(self):
        self.summary_text.delete("1.0", tk.END)
        self.summary_text.insert("1.0", self.report["narrative_summary"])
        for key in self.tables:
            render_treeview(self.tables[key], self.report.get(key, []))

    def _export_report(self):
        if not self.report:
            messagebox.showinfo("No Report", "Run the learner activity dashboard first.")
            return

        target_dir = filedialog.askdirectory(title="Choose Export Folder")
        if not target_dir:
            return

        target = Path(target_dir)
        (target / "learner_activity_narrative_summary.txt").write_text(self.report["narrative_summary"], encoding="utf-8")
        write_rows_to_csv(target / "learner_activity_kpis.csv", self.report["kpis"])
        write_rows_to_csv(target / "learner_activity_hourly_rhythm.csv", self.report["hourly_rhythm"])
        write_rows_to_csv(target / "learner_activity_user_day.csv", self.report["user_day"])
        write_rows_to_csv(target / "learner_activity_top_activities.csv", self.report["top_activities"])
        write_rows_to_csv(target / "learner_activity_assignment_vs_organic.csv", self.report["activity_mix"])
        write_rows_to_csv(target / "learner_activity_weekly_bursts.csv", self.report["weekly_bursts"])
        write_rows_to_csv(target / "learner_activity_org_breakdown.csv", self.report["org_breakdown"])
        write_rows_to_csv(target / "learner_activity_due_pressure.csv", self.report["due_pressure"])
        (target / "learner_activity_sql_queries.txt").write_text(
            "\n\n".join(f"{name}\n{'=' * len(name)}\n{sql}" for name, sql in self.report["sql"].items()),
            encoding="utf-8",
        )
        messagebox.showinfo("Export Complete", f"Learner activity dashboard exported to:\n{target}")


def write_rows_to_csv(path, rows):
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def render_treeview(tree, rows):
    tree.delete(*tree.get_children())
    if not rows:
        tree["columns"] = ()
        return
    columns = list(rows[0].keys())
    tree["columns"] = columns
    for column in columns:
        tree.heading(column, text=column, command=lambda col=column, widget=tree: sort_treeview(widget, col, False))
        tree.column(column, width=150, anchor="w")
    for row in rows:
        tree.insert("", tk.END, values=[row.get(column, "") for column in columns])


def sort_treeview(tree, column, reverse):
    values = [(tree.set(item, column), item) for item in tree.get_children("")]
    try:
        values.sort(key=lambda item: float(item[0]) if item[0] not in ("", None) else float("-inf"), reverse=reverse)
    except ValueError:
        values.sort(key=lambda item: item[0], reverse=reverse)
    for idx, (_, item) in enumerate(values):
        tree.move(item, "", idx)
    tree.heading(column, command=lambda: sort_treeview(tree, column, not reverse))


def render_skillsoft_report(window):
    report = window.report
    analysis_year = report["analysis_year"]
    comparison_year = report["comparison_year"]
    window.summary_text.delete("1.0", tk.END)
    window.summary_text.insert("1.0", report["narrative_summary"])
    render_treeview(window.tables["weekly"], report["weekly_summary"])
    render_treeview(window.tables["drivers_2025"], report["top_drivers_by_week"][comparison_year])
    render_treeview(window.tables["drivers_2026"], report["top_drivers_by_week"][analysis_year])
    render_treeview(window.tables["missing"], report["missing_activities"])
    render_treeview(window.tables["new"], report["new_activities"])
    render_treeview(window.tables["spike"], report["spike_analysis"]["rows"])
