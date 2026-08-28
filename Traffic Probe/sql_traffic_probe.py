from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path


APP_DIR = Path(__file__).resolve().parent
DEFAULT_HELPER = APP_DIR.parent / "invoke-sql-json.ps1"
DEFAULT_QUERY_FILE = APP_DIR / "sql_traffic_probe_queries.json"


BUILT_IN_QUERIES = [
    {
        "name": "Schema tables",
        "sql": (
            "SELECT TOP 5 TABLE_SCHEMA, TABLE_NAME "
            "FROM INFORMATION_SCHEMA.TABLES "
            "WHERE TABLE_TYPE = 'BASE TABLE' "
            "ORDER BY TABLE_SCHEMA, TABLE_NAME;"
        ),
    },
    {
        "name": "Person sample",
        "sql": "SELECT TOP 5 PersonPK, PersonNumber, FirstName, LastName FROM Person ORDER BY PersonPK DESC;",
    },
    {
        "name": "Activity sample",
        "sql": (
            "SELECT TOP 5 Activity_PK, Code, ActivityName, Active, LstUpd "
            "FROM TBL_TMX_ACTIVITY "
            "ORDER BY Activity_PK DESC;"
        ),
    },
    {
        "name": "Attempt sample",
        "sql": (
            "SELECT TOP 5 Attempt_PK, EmpFK, ActivityFK, CompletionStatus, StartDt, EndDt, ActualLstUpd "
            "FROM TBL_TMX_ATTEMPT;"
        ),
    },
    {
        "name": "Login sample",
        "sql": "SELECT TOP 5 PersonFK, LogActionTM FROM CFR_USERLOGIN ORDER BY LogActionTM DESC;",
    },
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run small SQL Server probe queries on a timer so network traffic can be traced "
            "between this workstation, the portal, gateway, and IP tunnel."
        )
    )
    parser.add_argument(
        "--duration-minutes",
        type=float,
        default=10.0,
        help="Total runtime in minutes. Default: 10.",
    )
    parser.add_argument(
        "--interval-seconds",
        type=float,
        default=30.0,
        help="Seconds between probe cycles. Use 20 or 30 for the requested trace cadence. Default: 30.",
    )
    parser.add_argument(
        "--query-file",
        type=Path,
        default=DEFAULT_QUERY_FILE,
        help=f"JSON file containing probe queries. Default: {DEFAULT_QUERY_FILE.name}.",
    )
    parser.add_argument(
        "--helper",
        type=Path,
        default=DEFAULT_HELPER,
        help=f"PowerShell SQL helper to call. Default: {DEFAULT_HELPER.name}.",
    )
    parser.add_argument(
        "--query-timeout-seconds",
        type=int,
        default=60,
        help="Per-query SQL timeout. Default: 60.",
    )
    parser.add_argument(
        "--login-timeout-seconds",
        type=int,
        default=15,
        help="SQL login timeout. Default: 15.",
    )
    parser.add_argument(
        "--log-file",
        type=Path,
        default=None,
        help="Optional log path. Default: sql_traffic_probe_YYYYMMDD_HHMMSS.log.",
    )
    parser.add_argument(
        "--show-rows",
        action="store_true",
        help="Print returned rows. By default only row counts and timings are printed.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the enabled probes and exit without running SQL.",
    )
    parser.add_argument(
        "--max-cycles",
        type=int,
        default=None,
        help="Optional cycle limit, mostly useful for testing.",
    )
    return parser.parse_args()


def load_queries(path: Path) -> list[dict]:
    queries = BUILT_IN_QUERIES
    if path.exists():
        with path.open("r", encoding="utf-8") as handle:
            queries = json.load(handle)

    if not isinstance(queries, list):
        raise ValueError(f"Query file must contain a JSON list: {path}")

    enabled_queries = []
    for index, query in enumerate(queries, start=1):
        if not isinstance(query, dict):
            raise ValueError(f"Query #{index} must be an object.")
        if query.get("enabled", True) is False:
            continue
        name = str(query.get("name") or f"Probe {index}").strip()
        sql = str(query.get("sql") or "").strip()
        if not sql:
            raise ValueError(f"Probe '{name}' is missing sql.")
        enabled_queries.append({"name": name, "sql": sql})

    if not enabled_queries:
        raise ValueError("No enabled probe queries were found.")

    return enabled_queries


def default_log_file() -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return APP_DIR / f"sql_traffic_probe_{stamp}.log"


def write_line(message: str, log_handle) -> None:
    print(message, flush=True)
    if log_handle:
        log_handle.write(message + "\n")
        log_handle.flush()


def run_probe(helper: Path, query: str, login_timeout: int, query_timeout: int) -> dict:
    command = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(helper),
        "-Query",
        query,
        "-LoginTimeoutSeconds",
        str(login_timeout),
        "-QueryTimeoutSeconds",
        str(query_timeout),
    ]

    completed = subprocess.run(
        command,
        cwd=str(APP_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip() or "Unknown query error."
        raise RuntimeError(detail)

    payload = completed.stdout.strip()
    if not payload:
        return {"columns": [], "rows": [], "rowCount": 0}
    return json.loads(payload)


def main() -> int:
    args = parse_args()
    helper = args.helper.resolve()

    if not helper.exists():
        print(f"SQL helper not found: {helper}", file=sys.stderr)
        return 2

    try:
        probes = load_queries(args.query_file)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Could not load probe queries: {exc}", file=sys.stderr)
        return 2

    if args.dry_run:
        print(f"SQL helper: {helper}")
        print(f"Query file: {args.query_file}")
        print(f"Enabled probes: {len(probes)}")
        for probe in probes:
            print(f"\n[{probe['name']}]\n{probe['sql']}")
        return 0

    duration_seconds = max(1.0, args.duration_minutes * 60.0)
    interval_seconds = max(1.0, args.interval_seconds)
    end_at = datetime.now() + timedelta(seconds=duration_seconds)
    log_path = args.log_file or default_log_file()

    failures = 0
    cycles = 0

    with log_path.open("a", encoding="utf-8") as log_handle:
        write_line("SQL traffic probe starting", log_handle)
        write_line(f"Started: {datetime.now().isoformat(timespec='seconds')}", log_handle)
        write_line(f"Helper: {helper}", log_handle)
        write_line(f"Query file: {args.query_file}", log_handle)
        write_line(f"Probes per cycle: {len(probes)}", log_handle)
        write_line(f"Duration minutes: {args.duration_minutes}", log_handle)
        write_line(f"Interval seconds: {interval_seconds:g}", log_handle)
        write_line(f"Log file: {log_path}", log_handle)

        while datetime.now() < end_at:
            cycles += 1
            cycle_started_at = datetime.now()
            cycle_started_monotonic = time.monotonic()
            write_line("", log_handle)
            write_line(f"Cycle {cycles} started {cycle_started_at.isoformat(timespec='seconds')}", log_handle)

            for probe in probes:
                started = time.monotonic()
                try:
                    result = run_probe(
                        helper=helper,
                        query=probe["sql"],
                        login_timeout=args.login_timeout_seconds,
                        query_timeout=args.query_timeout_seconds,
                    )
                    elapsed_ms = (time.monotonic() - started) * 1000
                    row_count = result.get("rowCount", len(result.get("rows", [])))
                    write_line(f"OK    {probe['name']} rows={row_count} elapsed_ms={elapsed_ms:.0f}", log_handle)
                    if args.show_rows:
                        write_line(json.dumps(result.get("rows", []), indent=2), log_handle)
                except Exception as exc:
                    failures += 1
                    elapsed_ms = (time.monotonic() - started) * 1000
                    write_line(f"ERROR {probe['name']} elapsed_ms={elapsed_ms:.0f} detail={exc}", log_handle)

            if args.max_cycles is not None and cycles >= args.max_cycles:
                break

            remaining_seconds = (end_at - datetime.now()).total_seconds()
            if remaining_seconds <= 0:
                break

            cycle_elapsed = time.monotonic() - cycle_started_monotonic
            sleep_seconds = min(max(0.0, interval_seconds - cycle_elapsed), remaining_seconds)
            if sleep_seconds > 0:
                write_line(f"Sleeping {sleep_seconds:.1f}s before next cycle", log_handle)
                time.sleep(sleep_seconds)

        write_line("", log_handle)
        write_line(f"Finished: {datetime.now().isoformat(timespec='seconds')}", log_handle)
        write_line(f"Cycles completed: {cycles}", log_handle)
        write_line(f"Probe failures: {failures}", log_handle)

    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
