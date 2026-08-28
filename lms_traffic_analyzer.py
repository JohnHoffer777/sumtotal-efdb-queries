from __future__ import annotations

import argparse
import csv
import json
import math
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable


DATE_FORMATS = (
    "%m/%d/%Y %I:%M:%S %p",
    "%m/%d/%Y %H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
)

TRUE_VALUES = {"1", "true", "t", "yes", "y"}

APP_DIR = Path(__file__).resolve().parent
DEFAULT_SQL_HELPER = Path("invoke-sql-json.ps1")

THERAPEUTIC_AREA_CODES = (
    "PRG0090-160824-120753",
    "REGG-02924",
    "REGG-02925",
    "REGG-02926",
    "REGG-02927",
    "REGG-02928",
    "REGG-02929",
    "REGG-02930",
    "REGG-02931",
    "COURSE CODE",
    "CDSD-PD-TU-TAHEMONC-00003",
    "PRG0090",
    "CDSD-PD-TU-TAHEMONC-00011",
    "CDSD-PD-TUHEMONC-00012",
    "GCD-PRDE-TU-TAIRD-00006R01-COURSE",
    "GCD-PRDE-TU-TAIRD-IRD-00007R01-COURSE",
    "GCD-PRDE-TU-TAIRD-00002R01-COURSE",
    "GCD-PRDE-TU-TAIRD-IRD-00001R01-COURSE",
    "GCD-PRDE-TU-TAIRD-00003R01-COURSE",
    "GCD-PRDE-TU-TAIRD-00004R01-COURSE",
    "GCD-PRDE-TU-TAIRD-00008R01-COURSE",
    "GCD-PRDE-TU-TAIRD-00005R01-COURSE",
    "GCD-PRDE-TU-TAIRD-00009R01-COURSE",
    "GCD-PRDE-TU-TAIRD-00011R01-COURSE",
    "GCD-PRDE-TU-TAIRD-00010R01-COURSE",
    "PRMGT-VACD-00001",
    "PRMGT-VACD-00006",
    "PRMGT-VACD-00003",
    "PRMGT-VACD-00005",
    "PRMGT-VACD-00002",
    "PRMGT-VACD-00004",
    "PM-00001",
    "PM-00002",
    "PM-00003",
    "CLN-GEN-00208",
    "MEDC3ASE-CLIENTPD59",
    "GCD-PRDE-TU-TARDP-00001R01-COURSE",
    "CDSD-PD-TURDP-00002R01-DOC",
    "CDSD-PD-TUGENMED-00004R01-COURSE",
    "CDSD-PD-TUGENMED-00005R01-COURSE",
    "CDSD-PD-TUGENMED-00006R01-COURSE",
    "CDSD-PD-TUGENMED-00007R01-COURSE",
    "CLN-GEN-00025",
    "CLN-GEN-00049",
    "CLN-GEN-00050",
    "CLN-GEN-00077",
    "CLN9-08134-01",
    "CLN9-08184-01",
    "CLN9-08709_11-DEC-2012_COURSE",
    "CLN9-08873_07-MAY-2013_COURSE",
    "CLN9-08874_26-JUN-2013_COURSE",
    "CLN9-08879_15-APR-2014_COURSE",
    "CLN9-08880R00A-COURSE",
)


@dataclass(frozen=True)
class Session:
    source_file: str
    user_id: str
    session_id: str
    start: datetime
    end: datetime
    duration_seconds: float
    total_event_count: int
    login_event_count: int
    attempt_start_count: int
    attempt_end_count: int
    attempt_records_in_session: int
    distinct_activity_count: int
    has_attempt_start: bool
    has_attempt_end: bool
    has_lrs_attempt: bool
    user_name: str
    employee_name: str
    user_type: str
    is_guest_user: bool
    is_super_admin: bool
    is_stmonitor_only: bool
    is_obvious_nonhuman: bool

    @property
    def is_course_related(self) -> bool:
        return (
            self.has_attempt_start
            or self.has_attempt_end
            or self.has_lrs_attempt
            or self.attempt_start_count > 0
            or self.attempt_end_count > 0
            or self.attempt_records_in_session > 0
            or self.distinct_activity_count > 0
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Analyze LMS session extracts to produce traffic, concurrency, noise-filter, "
            "and course/player behavior metrics that are more auditable than Matomo-style totals."
        )
    )
    parser.add_argument(
        "session_csv",
        nargs="*",
        type=Path,
        help=(
            "One or more session extract CSVs. If omitted, the script uses "
            "march_2026_sessions_enriched.csv when present in the current folder."
        ),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("traffic_analysis_output"),
        help="Folder for generated report files. Default: traffic_analysis_output.",
    )
    parser.add_argument(
        "--slot-minutes",
        type=int,
        default=5,
        help="Concurrency bucket size in minutes. Default: 5.",
    )
    parser.add_argument(
        "--label",
        default=None,
        help="Optional report label. Default: derived from input file names.",
    )
    parser.add_argument(
        "--timezone-note",
        default="Not found in the session extract; timestamps are treated as local database/export time.",
        help="Timezone note to include in the report.",
    )
    parser.add_argument(
        "--start",
        default=None,
        help="Optional inclusive analysis start, for example 2026-03-01 or 2026-03-01T00:00:00.",
    )
    parser.add_argument(
        "--end",
        default=None,
        help="Optional exclusive analysis end, for example 2026-04-01 or 2026-04-01T00:00:00.",
    )
    parser.add_argument(
        "--window-mode",
        choices=("start", "overlap"),
        default="start",
        help=(
            "How --start/--end filters sessions. 'start' keeps sessions whose session_start_ts "
            "is inside the window. 'overlap' keeps sessions that touch the window. Default: start."
        ),
    )
    parser.add_argument(
        "--exclude-obvious-nonhuman",
        action="store_true",
        help="Exclude rows flagged is_obvious_nonhuman=1 from the primary analysis.",
    )
    parser.add_argument(
        "--exclude-stmonitor-only",
        action="store_true",
        help="Exclude rows flagged is_stmonitor_only=1 from the primary analysis.",
    )
    parser.add_argument(
        "--include-activity-launches",
        action="store_true",
        help=(
            "Run a SQL launch rollup for top non-SkillSoft, SkillSoft, and "
            "Therapeutic Area Training activities. Requires --start, --end, and SQL helper access."
        ),
    )
    parser.add_argument(
        "--sql-helper",
        type=Path,
        default=DEFAULT_SQL_HELPER,
        help=f"PowerShell SQL JSON helper used by --include-activity-launches. Default: {DEFAULT_SQL_HELPER}.",
    )
    parser.add_argument(
        "--activity-top-n",
        type=int,
        default=10,
        help="Rows per activity-launch category. Default: 10.",
    )
    parser.add_argument(
        "--activity-query-timeout-seconds",
        type=int,
        default=300,
        help="SQL timeout for the activity launch rollup. Default: 300.",
    )
    return parser.parse_args()


def pick_input_files(paths: list[Path]) -> list[Path]:
    if paths:
        return paths
    default_path = Path("march_2026_sessions_enriched.csv")
    if default_path.exists():
        return [default_path]
    raise SystemExit(
        "No session CSVs were supplied and march_2026_sessions_enriched.csv was not found."
    )


def parse_datetime(value: str, field_name: str) -> datetime:
    text = (value or "").strip()
    if not text:
        raise ValueError(f"Missing required datetime field: {field_name}")
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"Could not parse {field_name}: {text}") from exc


def parse_optional_datetime(value: str | None, field_name: str) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        text += "T00:00:00"
    return parse_datetime(text, field_name)


def sql_datetime(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%S")


def sql_literal(value: str) -> str:
    return value.replace("'", "''")


def build_activity_launch_query(start: datetime, end: datetime, top_n: int) -> str:
    top_n = max(1, int(top_n))
    code_values = ",\n        ".join(
        f"(N'{sql_literal(code)}')" for code in sorted(set(THERAPEUTIC_AREA_CODES))
    )
    start_text = sql_datetime(start)
    end_text = sql_datetime(end)
    normalized_code = (
        "UPPER(REPLACE(REPLACE(REPLACE(LTRIM(RTRIM(lb.ActivityCode)), "
        "NCHAR(8203), N''), NCHAR(65279), N''), NCHAR(160), N' '))"
    )

    return f"""
DECLARE @StartDate datetime = CAST('{start_text}' AS datetime);
DECLARE @EndDate datetime = CAST('{end_text}' AS datetime);

WITH therapeutic_codes(ActivityCode) AS (
    SELECT NormalizedCode
    FROM (VALUES
        {code_values}
    ) v(RawCode)
    CROSS APPLY (
        SELECT UPPER(REPLACE(REPLACE(REPLACE(LTRIM(RTRIM(RawCode)), NCHAR(8203), N''), NCHAR(65279), N''), NCHAR(160), N' ')) AS NormalizedCode
    ) n
),
launch_base AS (
    SELECT
        COALESCE(NULLIF(da.ActivityCode, ''), NULLIF(ta.Code, ''), CAST(da.SourceID AS varchar(64)), CAST(faa.DimActivityId AS varchar(64))) AS ActivityCode,
        COALESCE(NULLIF(da.ActivityName, ''), NULLIF(ta.ActivityName, ''), '(Unnamed Activity)') AS ActivityName,
        da.ActivityType,
        da.ActivityPrimaryDomain,
        COALESCE(CAST(faa.EmployeeSourceId AS varchar(64)), CAST(faa.DimEmployeeId AS varchar(64))) AS LearnerId,
        CAST(faa.AttemptSourceId AS varchar(64)) AS AttemptSourceId,
        CAST(faa.StartDate AS datetime) AS LaunchDateTime
    FROM Analytics.FactActivityAttempt faa
    INNER JOIN Analytics.DimActivity da
        ON da.DimActivityId = faa.DimActivityId
    LEFT JOIN dbo.TBL_TMX_ACTIVITY ta
        ON ta.Activity_PK = da.SourceID
    WHERE faa.StartDate >= @StartDate
      AND faa.StartDate < @EndDate
),
launch_enriched AS (
    SELECT
        lb.ActivityCode,
        {normalized_code} AS NormalizedActivityCode,
        lb.ActivityName,
        lb.ActivityType,
        lb.ActivityPrimaryDomain,
        lb.LearnerId,
        lb.AttemptSourceId,
        lb.LaunchDateTime,
        CASE WHEN {normalized_code} LIKE N'SKIL%' THEN 1 ELSE 0 END AS IsSkillSoft,
        CASE
            WHEN {normalized_code} LIKE N'CLN9-%' THEN 1
            WHEN EXISTS (
                SELECT 1
                FROM therapeutic_codes tc
                WHERE tc.ActivityCode = {normalized_code}
            ) THEN 1
            ELSE 0
        END AS IsTherapeuticAreaTraining
    FROM launch_base lb
),
category_rows AS (
    SELECT
        'Non-SkillSoft' AS Category,
        ActivityCode,
        NormalizedActivityCode,
        ActivityName,
        ActivityType,
        ActivityPrimaryDomain,
        LearnerId,
        AttemptSourceId,
        LaunchDateTime
    FROM launch_enriched
    WHERE IsSkillSoft = 0

    UNION ALL

    SELECT
        'SkillSoft' AS Category,
        ActivityCode,
        NormalizedActivityCode,
        ActivityName,
        ActivityType,
        ActivityPrimaryDomain,
        LearnerId,
        AttemptSourceId,
        LaunchDateTime
    FROM launch_enriched
    WHERE IsSkillSoft = 1

    UNION ALL

    SELECT
        'Therapeutic Area Training' AS Category,
        ActivityCode,
        NormalizedActivityCode,
        ActivityName,
        ActivityType,
        ActivityPrimaryDomain,
        LearnerId,
        AttemptSourceId,
        LaunchDateTime
    FROM launch_enriched
    WHERE IsTherapeuticAreaTraining = 1
),
rollup AS (
    SELECT
        Category,
        ActivityCode,
        ActivityName,
        ActivityType,
        ActivityPrimaryDomain,
        COUNT(*) AS Launches,
        COUNT(DISTINCT LearnerId) AS UniqueLaunchers,
        COUNT(DISTINCT AttemptSourceId) AS DistinctAttemptSources,
        MIN(LaunchDateTime) AS FirstLaunchAt,
        MAX(LaunchDateTime) AS LastLaunchAt
    FROM category_rows
    GROUP BY Category, ActivityCode, ActivityName, ActivityType, ActivityPrimaryDomain
),
ranked AS (
    SELECT
        Category,
        ROW_NUMBER() OVER (
            PARTITION BY Category
            ORDER BY Launches DESC, UniqueLaunchers DESC, ActivityCode
        ) AS CategoryRank,
        ActivityCode,
        ActivityName,
        ActivityType,
        ActivityPrimaryDomain,
        Launches,
        UniqueLaunchers,
        DistinctAttemptSources,
        FirstLaunchAt,
        LastLaunchAt
    FROM rollup
)
SELECT
    Category,
    CategoryRank,
    ActivityCode,
    ActivityName,
    ActivityType,
    ActivityPrimaryDomain,
    Launches,
    UniqueLaunchers,
    DistinctAttemptSources,
    FirstLaunchAt,
    LastLaunchAt
FROM ranked
WHERE CategoryRank <= {top_n}
ORDER BY
    CASE Category
        WHEN 'Non-SkillSoft' THEN 1
        WHEN 'SkillSoft' THEN 2
        WHEN 'Therapeutic Area Training' THEN 3
        ELSE 4
    END,
    CategoryRank;
""".strip()


def run_sql_helper(helper: Path, query: str, timeout_seconds: int) -> list[dict[str, Any]]:
    helper_path = helper if helper.is_absolute() else APP_DIR / helper
    helper_path = helper_path.resolve()
    if not helper_path.exists():
        raise FileNotFoundError(f"SQL helper not found: {helper_path}")

    command = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(helper_path),
        "-Query",
        query,
        "-QueryTimeoutSeconds",
        str(timeout_seconds),
    ]
    completed = subprocess.run(
        command,
        cwd=str(helper_path.parent),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip() or "Unknown SQL helper error."
        raise RuntimeError(detail)
    payload = json.loads(completed.stdout.strip() or "{}")
    rows = payload.get("rows", [])
    if not isinstance(rows, list):
        raise ValueError("SQL helper returned an unexpected payload shape.")
    return rows


def read_text(row: dict[str, str], *names: str) -> str:
    for name in names:
        value = row.get(name)
        if value is not None:
            return value.strip()
    return ""


def read_int(row: dict[str, str], *names: str) -> int:
    text = read_text(row, *names)
    if not text:
        return 0
    try:
        return int(float(text))
    except ValueError:
        return 0


def read_float(row: dict[str, str], *names: str) -> float:
    text = read_text(row, *names)
    if not text:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def read_bool(row: dict[str, str], *names: str) -> bool:
    return read_text(row, *names).lower() in TRUE_VALUES


def load_sessions(path: Path) -> list[Session]:
    sessions: list[Session] = []
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        for row_number, row in enumerate(reader, start=2):
            start = parse_datetime(read_text(row, "session_start_ts", "start"), "session_start_ts")
            end = parse_datetime(read_text(row, "session_end_ts", "end"), "session_end_ts")
            if end < start:
                raise ValueError(f"{path}:{row_number} has session_end_ts before session_start_ts")

            duration_seconds = read_float(row, "session_duration_seconds", "duration_seconds")
            if duration_seconds <= 0 and end > start:
                duration_seconds = (end - start).total_seconds()

            sessions.append(
                Session(
                    source_file=str(path),
                    user_id=read_text(row, "user_id", "PersonFK", "DimEmployeeId"),
                    session_id=read_text(row, "session_id") or f"{path.name}:{row_number}",
                    start=start,
                    end=end,
                    duration_seconds=duration_seconds,
                    total_event_count=read_int(row, "total_event_count", "event_count"),
                    login_event_count=read_int(row, "login_event_count"),
                    attempt_start_count=read_int(row, "attempt_start_count"),
                    attempt_end_count=read_int(row, "attempt_end_count"),
                    attempt_records_in_session=read_int(row, "attempt_records_in_session"),
                    distinct_activity_count=read_int(row, "distinct_activity_count"),
                    has_attempt_start=read_bool(row, "has_attempt_start"),
                    has_attempt_end=read_bool(row, "has_attempt_end"),
                    has_lrs_attempt=read_bool(row, "has_lrs_attempt"),
                    user_name=read_text(row, "UserName", "user_name"),
                    employee_name=read_text(row, "EmployeeName", "employee_name"),
                    user_type=read_text(row, "UserType", "user_type"),
                    is_guest_user=read_bool(row, "IsGuestuser", "is_guest_user"),
                    is_super_admin=read_bool(row, "IsSuperAdmin", "is_super_admin"),
                    is_stmonitor_only=read_bool(row, "is_stmonitor_only"),
                    is_obvious_nonhuman=read_bool(row, "is_obvious_nonhuman"),
                )
            )
    return sessions


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * pct
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * weight


def round_or_none(value: float | None, digits: int = 2) -> float | None:
    if value is None:
        return None
    return round(value, digits)


def summarize_sessions(sessions: list[Session]) -> dict[str, Any]:
    durations = [session.duration_seconds for session in sessions]
    users = {session.user_id for session in sessions if session.user_id}
    event_total = sum(session.total_event_count for session in sessions)
    course_sessions = sum(1 for session in sessions if session.is_course_related)
    nonhuman_sessions = sum(1 for session in sessions if session.is_obvious_nonhuman)
    stmonitor_sessions = sum(1 for session in sessions if session.is_stmonitor_only)

    return {
        "sessions": len(sessions),
        "distinct_users": len(users),
        "total_events": event_total,
        "course_related_sessions": course_sessions,
        "course_related_share": round_or_none(course_sessions / len(sessions), 4) if sessions else None,
        "obvious_nonhuman_sessions": nonhuman_sessions,
        "stmonitor_only_sessions": stmonitor_sessions,
        "duration_seconds": {
            "mean": round_or_none(sum(durations) / len(durations)) if durations else None,
            "median": round_or_none(percentile(durations, 0.50)),
            "p75": round_or_none(percentile(durations, 0.75)),
            "p90": round_or_none(percentile(durations, 0.90)),
            "p95": round_or_none(percentile(durations, 0.95)),
            "max": round_or_none(max(durations)) if durations else None,
        },
    }


def noise_filter_summaries(sessions: list[Session]) -> dict[str, dict[str, Any]]:
    scenarios = {
        "no_filter": sessions,
        "remove_under_10_seconds": [
            session for session in sessions if session.duration_seconds >= 10
        ],
        "remove_single_event": [
            session for session in sessions if session.total_event_count > 1
        ],
        "remove_under_10_seconds_and_single_event": [
            session
            for session in sessions
            if session.duration_seconds >= 10 and session.total_event_count > 1
        ],
    }
    return {name: summarize_sessions(rows) for name, rows in scenarios.items()}


def filter_to_window(
    sessions: list[Session],
    start: datetime | None,
    end: datetime | None,
    mode: str,
) -> list[Session]:
    if start is None and end is None:
        return sessions

    filtered: list[Session] = []
    for session in sessions:
        if mode == "overlap":
            starts_before_end = end is None or session.start < end
            ends_after_start = start is None or session.end >= start
            keep = starts_before_end and ends_after_start
        else:
            starts_after_start = start is None or session.start >= start
            starts_before_end = end is None or session.start < end
            keep = starts_after_start and starts_before_end
        if keep:
            filtered.append(session)
    return filtered


def floor_time(value: datetime, slot: timedelta) -> datetime:
    epoch = datetime(1970, 1, 1)
    slot_seconds = slot.total_seconds()
    seconds = (value - epoch).total_seconds()
    return epoch + timedelta(seconds=math.floor(seconds / slot_seconds) * slot_seconds)


def ceil_time(value: datetime, slot: timedelta) -> datetime:
    floored = floor_time(value, slot)
    return floored if floored == value else floored + slot


def compute_concurrency(sessions: list[Session], slot_minutes: int) -> list[dict[str, Any]]:
    if not sessions:
        return []
    slot = timedelta(minutes=slot_minutes)
    slot_seconds = slot.total_seconds()
    base = floor_time(min(session.start for session in sessions), slot)
    final = ceil_time(max(session.end for session in sessions), slot)
    slot_count = int((final - base).total_seconds() // slot_seconds) + 1
    diff = [0] * (slot_count + 2)

    for session in sessions:
        start_idx = int((floor_time(session.start, slot) - base).total_seconds() // slot_seconds)
        if session.end > session.start:
            end_offset = (session.end - base).total_seconds() - 0.000001
            end_idx = int(max(start_idx, math.floor(end_offset / slot_seconds)))
        else:
            end_idx = start_idx
        diff[start_idx] += 1
        diff[end_idx + 1] -= 1

    rows: list[dict[str, Any]] = []
    current = 0
    for index in range(slot_count):
        current += diff[index]
        rows.append(
            {
                "slot_start": (base + slot * index).strftime("%Y-%m-%d %H:%M:%S"),
                "concurrent_sessions": current,
            }
        )
    return rows


def summarize_concurrency(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {
            "slots": 0,
            "peak_concurrent_sessions": None,
            "peak_slot_start": None,
            "p95_concurrent_sessions": None,
            "average_concurrent_sessions": None,
        }
    counts = [float(row["concurrent_sessions"]) for row in rows]
    peak = max(rows, key=lambda row: row["concurrent_sessions"])
    return {
        "slots": len(rows),
        "peak_concurrent_sessions": int(peak["concurrent_sessions"]),
        "peak_slot_start": peak["slot_start"],
        "p95_concurrent_sessions": round_or_none(percentile(counts, 0.95)),
        "average_concurrent_sessions": round_or_none(sum(counts) / len(counts)),
    }


def summarize_time_of_day(sessions: list[Session]) -> list[dict[str, Any]]:
    buckets: dict[tuple[int, int], list[Session]] = defaultdict(list)
    for session in sessions:
        buckets[(session.start.weekday(), session.start.hour)].append(session)

    rows: list[dict[str, Any]] = []
    for (weekday_num, hour), bucket_sessions in sorted(buckets.items()):
        rows.append(
            {
                "weekday_num": weekday_num,
                "weekday": bucket_sessions[0].start.strftime("%A"),
                "hour": hour,
                "sessions": len(bucket_sessions),
                "distinct_users": len({session.user_id for session in bucket_sessions if session.user_id}),
                "total_events": sum(session.total_event_count for session in bucket_sessions),
                "avg_duration_seconds": round_or_none(
                    sum(session.duration_seconds for session in bucket_sessions) / len(bucket_sessions)
                ),
                "course_related_sessions": sum(1 for session in bucket_sessions if session.is_course_related),
            }
        )
    return rows


def summarize_course_behavior(sessions: list[Session]) -> dict[str, Any]:
    related = [session for session in sessions if session.is_course_related]
    not_related = [session for session in sessions if not session.is_course_related]
    return {
        "course_related": summarize_sessions(related),
        "not_course_related": summarize_sessions(not_related),
        "with_attempt_start": sum(1 for session in sessions if session.has_attempt_start),
        "with_attempt_end": sum(1 for session in sessions if session.has_attempt_end),
        "with_lrs_attempt": sum(1 for session in sessions if session.has_lrs_attempt),
        "attempt_records_in_sessions": sum(session.attempt_records_in_session for session in sessions),
        "distinct_activities_in_sessions": sum(session.distinct_activity_count for session in sessions),
    }


def summarize_cohorts(sessions: list[Session]) -> list[dict[str, Any]]:
    first_seen: dict[str, datetime] = {}
    month_users: dict[str, set[str]] = defaultdict(set)
    month_sessions: Counter[str] = Counter()

    for session in sessions:
        if not session.user_id:
            continue
        first_seen[session.user_id] = min(first_seen.get(session.user_id, session.start), session.start)
        month_key = session.start.strftime("%Y-%m")
        month_users[month_key].add(session.user_id)
        month_sessions[month_key] += 1

    rows: list[dict[str, Any]] = []
    for month_key in sorted(month_users):
        month_start = datetime.strptime(month_key + "-01", "%Y-%m-%d")
        users = month_users[month_key]
        new_users = sum(1 for user_id in users if first_seen[user_id] >= month_start)
        returning_users = len(users) - new_users
        rows.append(
            {
                "month": month_key,
                "sessions": month_sessions[month_key],
                "distinct_users": len(users),
                "new_to_input_window_users": new_users,
                "returning_within_input_window_users": returning_users,
            }
        )
    return rows


def summarize_user_rollup(sessions: list[Session], limit: int = 50) -> list[dict[str, Any]]:
    by_user: dict[str, list[Session]] = defaultdict(list)
    for session in sessions:
        by_user[session.user_id].append(session)

    rows: list[dict[str, Any]] = []
    for user_id, user_sessions in by_user.items():
        first = min(session.start for session in user_sessions)
        last = max(session.end for session in user_sessions)
        sample = user_sessions[0]
        rows.append(
            {
                "user_id": user_id,
                "UserName": sample.user_name,
                "EmployeeName": sample.employee_name,
                "sessions": len(user_sessions),
                "total_events": sum(session.total_event_count for session in user_sessions),
                "total_duration_seconds": round_or_none(
                    sum(session.duration_seconds for session in user_sessions)
                ),
                "course_related_sessions": sum(1 for session in user_sessions if session.is_course_related),
                "first_session_start": first.strftime("%Y-%m-%d %H:%M:%S"),
                "last_session_end": last.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
    rows.sort(key=lambda row: (row["sessions"], row["total_events"]), reverse=True)
    return rows[:limit]


def summarize_overlaps(sessions: list[Session]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    by_user: dict[str, list[Session]] = defaultdict(list)
    for session in sessions:
        by_user[session.user_id].append(session)

    overlap_rows: list[dict[str, Any]] = []
    total_overlapping_sessions = 0
    users_with_overlap = 0
    max_user_simultaneous_sessions = 0

    for user_id, user_sessions in by_user.items():
        active_ends: list[datetime] = []
        user_overlap_count = 0
        user_max_simultaneous = 0
        sorted_sessions = sorted(user_sessions, key=lambda session: (session.start, session.end))
        for session in sorted_sessions:
            active_ends = [end for end in active_ends if end > session.start]
            if active_ends:
                user_overlap_count += 1
            active_ends.append(session.end)
            user_max_simultaneous = max(user_max_simultaneous, len(active_ends))

        max_user_simultaneous_sessions = max(max_user_simultaneous_sessions, user_max_simultaneous)
        if user_overlap_count:
            users_with_overlap += 1
            total_overlapping_sessions += user_overlap_count
            sample = sorted_sessions[0]
            overlap_rows.append(
                {
                    "user_id": user_id,
                    "UserName": sample.user_name,
                    "EmployeeName": sample.employee_name,
                    "sessions": len(sorted_sessions),
                    "overlapping_sessions": user_overlap_count,
                    "max_simultaneous_sessions": user_max_simultaneous,
                }
            )

    overlap_rows.sort(
        key=lambda row: (row["max_simultaneous_sessions"], row["overlapping_sessions"], row["sessions"]),
        reverse=True,
    )
    summary = {
        "users_with_overlap": users_with_overlap,
        "overlapping_sessions": total_overlapping_sessions,
        "max_simultaneous_sessions_for_one_user": max_user_simultaneous_sessions,
    }
    return summary, overlap_rows[:50]


def write_csv(
    path: Path,
    rows: Iterable[dict[str, Any]],
    fieldnames: list[str] | None = None,
) -> None:
    materialized = list(rows)
    if not materialized and not fieldnames:
        path.write_text("", encoding="utf-8")
        return
    if fieldnames is None:
        fieldnames = list(materialized[0].keys())
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(materialized)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def markdown_table(rows: list[dict[str, Any]], columns: list[str]) -> str:
    if not rows:
        return "_No rows._"
    header = "| " + " | ".join(columns) + " |"
    divider = "| " + " | ".join("---" for _ in columns) + " |"
    body = [
        "| " + " | ".join(str(row.get(column, "")) for column in columns) + " |"
        for row in rows
    ]
    return "\n".join([header, divider, *body])


def build_report(
    label: str,
    inputs: list[Path],
    output_dir: Path,
    summary: dict[str, Any],
    noise: dict[str, dict[str, Any]],
    concurrency: dict[str, Any],
    course_behavior: dict[str, Any],
    cohorts: list[dict[str, Any]],
    overlap_summary: dict[str, Any],
    timezone_note: str,
    analysis_window: dict[str, Any],
    activity_launch_rows: list[dict[str, Any]] | None = None,
) -> str:
    filter_rows = []
    for name, payload in noise.items():
        filter_rows.append(
            {
                "filter": name,
                "sessions": payload["sessions"],
                "distinct_users": payload["distinct_users"],
                "median_seconds": payload["duration_seconds"]["median"],
                "p95_seconds": payload["duration_seconds"]["p95"],
                "course_related": payload["course_related_sessions"],
            }
        )

    report = [
        f"# {label}",
        "",
        f"Generated: {datetime.now().isoformat(timespec='seconds')}",
        "",
        "## Inputs and Method",
        "",
        "Input session files:",
        *[f"- {path}" for path in inputs],
        "",
        f"Timezone assumption: {timezone_note}",
        "",
        f"Analysis window: {analysis_window['start'] or 'unbounded'} to {analysis_window['end'] or 'unbounded'} using {analysis_window['mode']} filtering.",
        "",
        "This report analyzes a prebuilt session-level extract. It does not infer page views from Matomo; it uses session start/end timestamps, event counts, attempt/course flags, and user flags already present in the extract.",
        "",
        (
            "The activity launch section queries all `Analytics.FactActivityAttempt.StartDate` launches in the same window, joined to `Analytics.DimActivity` and `TBL_TMX_ACTIVITY`. It does not apply a CDSD audience filter. SkillSoft is classified with `ActivityCode LIKE 'SKIL%'`; Therapeutic Area Training is classified by normalized code `CLN9-%` plus the curated code list from the prior manual TAT query."
            if activity_launch_rows is not None
            else ""
        ),
        "" if activity_launch_rows is not None else "",
        "Idle gaps greater than 5, 10, or 15 minutes require event-level rows inside each session. Those event-level rows were not found in the CSV extract, so that section is intentionally marked as not available here.",
        "",
        "## Overall",
        "",
        markdown_table(
            [
                {
                    "sessions": summary["sessions"],
                    "distinct_users": summary["distinct_users"],
                    "total_events": summary["total_events"],
                    "course_related": summary["course_related_sessions"],
                    "obvious_nonhuman": summary["obvious_nonhuman_sessions"],
                    "stmonitor_only": summary["stmonitor_only_sessions"],
                }
            ],
            [
                "sessions",
                "distinct_users",
                "total_events",
                "course_related",
                "obvious_nonhuman",
                "stmonitor_only",
            ],
        ),
        "",
        "## Duration",
        "",
        markdown_table(
            [summary["duration_seconds"]],
            ["mean", "median", "p75", "p90", "p95", "max"],
        ),
        "",
        "## Noise Filters",
        "",
        markdown_table(
            filter_rows,
            ["filter", "sessions", "distinct_users", "median_seconds", "p95_seconds", "course_related"],
        ),
        "",
        "## Concurrency",
        "",
        markdown_table(
            [concurrency],
            [
                "slots",
                "peak_concurrent_sessions",
                "peak_slot_start",
                "p95_concurrent_sessions",
                "average_concurrent_sessions",
            ],
        ),
        "",
        "## Learning Behavior",
        "",
        markdown_table(
            [
                {
                    "group": "course_related",
                    "sessions": course_behavior["course_related"]["sessions"],
                    "distinct_users": course_behavior["course_related"]["distinct_users"],
                    "median_seconds": course_behavior["course_related"]["duration_seconds"]["median"],
                    "p95_seconds": course_behavior["course_related"]["duration_seconds"]["p95"],
                },
                {
                    "group": "not_course_related",
                    "sessions": course_behavior["not_course_related"]["sessions"],
                    "distinct_users": course_behavior["not_course_related"]["distinct_users"],
                    "median_seconds": course_behavior["not_course_related"]["duration_seconds"]["median"],
                    "p95_seconds": course_behavior["not_course_related"]["duration_seconds"]["p95"],
                },
            ],
            ["group", "sessions", "distinct_users", "median_seconds", "p95_seconds"],
        ),
        "",
        "## Activity Launch Top 10",
        "",
        (
            markdown_table(
                activity_launch_rows,
                [
                    "Category",
                    "CategoryRank",
                    "ActivityCode",
                    "ActivityName",
                    "Launches",
                    "UniqueLaunchers",
                    "FirstLaunchAt",
                    "LastLaunchAt",
                ],
            )
            if activity_launch_rows is not None
            else "Not run. Use `--include-activity-launches` with `--start` and `--end` to query launch activity from SQL."
        ),
        "",
        "## New vs Returning",
        "",
        "Users are classified within the supplied input files. With a single month loaded, this means new-to-input-window, not new-to-LMS.",
        "",
        markdown_table(
            cohorts,
            [
                "month",
                "sessions",
                "distinct_users",
                "new_to_input_window_users",
                "returning_within_input_window_users",
            ],
        ),
        "",
        "## Multi-Session Overlap",
        "",
        markdown_table(
            [overlap_summary],
            [
                "users_with_overlap",
                "overlapping_sessions",
                "max_simultaneous_sessions_for_one_user",
            ],
        ),
        "",
        "## Outputs",
        "",
        f"- JSON summary: {output_dir / 'traffic_summary.json'}",
        f"- Markdown report: {output_dir / 'traffic_report.md'}",
        f"- Concurrency slots: {output_dir / 'concurrency_slots.csv'}",
        f"- Time-of-day distribution: {output_dir / 'time_of_day.csv'}",
        f"- Top users: {output_dir / 'top_users.csv'}",
        f"- Overlap users: {output_dir / 'overlapping_users.csv'}",
    ]
    if activity_launch_rows is not None:
        report.extend(
            [
                f"- Activity launch top 10: {output_dir / 'activity_launch_top10.csv'}",
                f"- Activity launch SQL: {output_dir / 'activity_launch_top10.sql'}",
            ]
        )
    return "\n".join(report) + "\n"


def main() -> int:
    args = parse_args()
    input_files = pick_input_files(args.session_csv)
    all_sessions: list[Session] = []
    for path in input_files:
        if not path.exists():
            raise SystemExit(f"Session CSV not found: {path}")
        all_sessions.extend(load_sessions(path))

    window_start = parse_optional_datetime(args.start, "--start")
    window_end = parse_optional_datetime(args.end, "--end")
    if window_start and window_end and window_end <= window_start:
        raise SystemExit("--end must be later than --start.")

    analysis_sessions = filter_to_window(
        all_sessions,
        start=window_start,
        end=window_end,
        mode=args.window_mode,
    )
    if args.exclude_obvious_nonhuman:
        analysis_sessions = [
            session for session in analysis_sessions if not session.is_obvious_nonhuman
        ]
    if args.exclude_stmonitor_only:
        analysis_sessions = [
            session for session in analysis_sessions if not session.is_stmonitor_only
        ]

    if not analysis_sessions:
        raise SystemExit("No sessions remained after filters.")

    label = args.label or "LMS Traffic Analysis"
    output_dir = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    summary = summarize_sessions(analysis_sessions)
    noise = noise_filter_summaries(analysis_sessions)
    concurrency_rows = compute_concurrency(analysis_sessions, args.slot_minutes)
    concurrency_summary = summarize_concurrency(concurrency_rows)
    concurrency_summary["slot_minutes"] = args.slot_minutes
    time_of_day_rows = summarize_time_of_day(analysis_sessions)
    course_behavior = summarize_course_behavior(analysis_sessions)
    cohorts = summarize_cohorts(analysis_sessions)
    user_rows = summarize_user_rollup(analysis_sessions)
    overlap_summary, overlap_rows = summarize_overlaps(analysis_sessions)
    activity_launch_rows: list[dict[str, Any]] | None = None
    activity_launch_sql_path: Path | None = None

    if args.include_activity_launches:
        if window_start is None or window_end is None:
            raise SystemExit("--include-activity-launches requires both --start and --end.")
        activity_launch_sql = build_activity_launch_query(
            window_start,
            window_end,
            args.activity_top_n,
        )
        activity_launch_sql_path = output_dir / "activity_launch_top10.sql"
        activity_launch_sql_path.write_text(activity_launch_sql + "\n", encoding="utf-8")
        activity_launch_rows = run_sql_helper(
            args.sql_helper,
            activity_launch_sql,
            args.activity_query_timeout_seconds,
        )

    payload = {
        "label": label,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "inputs": [str(path) for path in input_files],
        "all_loaded_sessions": len(all_sessions),
        "analysis_window": {
            "start": window_start.isoformat(timespec="seconds") if window_start else None,
            "end": window_end.isoformat(timespec="seconds") if window_end else None,
            "mode": args.window_mode,
        },
        "analysis_filters": {
            "exclude_obvious_nonhuman": args.exclude_obvious_nonhuman,
            "exclude_stmonitor_only": args.exclude_stmonitor_only,
        },
        "timezone_note": args.timezone_note,
        "source_tables_or_views": "Not found in session CSV. Use the original SQL extract or checklist.md to document raw tables.",
        "timestamp_fields": "session_start_ts and session_end_ts",
        "sessionization_logic": "Uses the prebuilt session_id/session_start_ts/session_end_ts fields from the session extract.",
        "idle_gap_metrics": "Not available from session-level extract; requires event-level telemetry inside each session.",
        "overall": summary,
        "noise_filters": noise,
        "concurrency": concurrency_summary,
        "course_behavior": course_behavior,
        "new_vs_returning": cohorts,
        "multi_session_overlap": overlap_summary,
        "activity_launches": {
            "included": args.include_activity_launches,
            "top_n_per_category": args.activity_top_n,
            "sql_file": str(activity_launch_sql_path) if activity_launch_sql_path else None,
            "rows": activity_launch_rows,
        },
    }

    write_json(output_dir / "traffic_summary.json", payload)
    write_csv(output_dir / "concurrency_slots.csv", concurrency_rows)
    write_csv(output_dir / "time_of_day.csv", time_of_day_rows)
    write_csv(output_dir / "top_users.csv", user_rows)
    write_csv(
        output_dir / "overlapping_users.csv",
        overlap_rows,
        fieldnames=[
            "user_id",
            "UserName",
            "EmployeeName",
            "sessions",
            "overlapping_sessions",
            "max_simultaneous_sessions",
        ],
    )
    if activity_launch_rows is not None:
        write_csv(
            output_dir / "activity_launch_top10.csv",
            activity_launch_rows,
            fieldnames=[
                "Category",
                "CategoryRank",
                "ActivityCode",
                "ActivityName",
                "ActivityType",
                "ActivityPrimaryDomain",
                "Launches",
                "UniqueLaunchers",
                "DistinctAttemptSources",
                "FirstLaunchAt",
                "LastLaunchAt",
            ],
        )
    report = build_report(
        label=label,
        inputs=input_files,
        output_dir=output_dir,
        summary=summary,
        noise=noise,
        concurrency=concurrency_summary,
        course_behavior=course_behavior,
        cohorts=cohorts,
        overlap_summary=overlap_summary,
        timezone_note=args.timezone_note,
        analysis_window=payload["analysis_window"],
        activity_launch_rows=activity_launch_rows,
    )
    (output_dir / "traffic_report.md").write_text(report, encoding="utf-8")

    print(f"Loaded sessions: {len(all_sessions)}")
    print(f"Analyzed sessions: {summary['sessions']}")
    print(f"Distinct users: {summary['distinct_users']}")
    print(
        "Peak concurrency: "
        f"{concurrency_summary['peak_concurrent_sessions']} at {concurrency_summary['peak_slot_start']}"
    )
    if activity_launch_rows is not None:
        print(f"Activity launch rows: {len(activity_launch_rows)}")
    print(f"Wrote report folder: {output_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
