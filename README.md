# SumTotal EFDB Queries

A working library of SumTotal Learn EFDB SQL, investigation queries, Python analysis tools, and PowerShell database runners.

The local folder is still named `SQL_TRY`; the recommended GitHub repository name is `sumtotal-efdb-queries`.

## Start here

- [Repository inventory](REPOSITORY_INVENTORY.md) — catalog of the Python, SQL, PowerShell, configuration, and reference assets.
- [Project memory](PROJECT_MEMORY.md) — canonical tenant-specific query rules and known data hazards.
- [Query reasoning framework](SupportFiles/query_reasoning_framework.md) — translates business questions into sources, grain, joins, and validation.
- [Data model reference](SupportFiles/sumtotal_data_model_reference.md) — transactional, analytics, audit, OData, and REST layers.

Generated CSV, Excel, PDF, PowerPoint, image, log, and `outputs/` artifacts are intentionally excluded from Git. Query source and reusable findings belong in the repository; report extracts remain local.

## Desktop App

Run the GUI with:

```powershell
python .\app.py
```

The app provides:

- a live list of tables from the connected database
- a curated SumTotal table list grouped by layer
- a saved-query list for common queries
- join templates for common paths
- auto-generated join suggestions when you multi-select related tables
- an `Analysis Tools` menu with a SkillSoft year-over-year evaluation workflow
- a SQL editor for ad hoc queries
- a styled dashboard with a textured header and color-coded summary cards
- a results grid
- copy/export/open-in-Excel actions

## SkillSoft Evaluation

Use `Analysis Tools` -> `SkillSoft Evaluation (2026 vs 2025)` to open the analysis window.

The evaluator uses:

- `TBL_TMX_ACTIVITY`
- `Analytics.DimActivity`
- `Analytics.FactActivityAttempt`

It filters to `ActivityCode LIKE 'SKIL_%'`, compares contract weeks across years, and renders:

- executive summary narrative
- weekly comparison table
- top drivers for 2025 and 2026
- activities taken last year but not this year
- new-this-year activities
- a focused Week 2 spike analysis

## LMS Traffic Analysis

Use `lms_traffic_analyzer.py` to analyze the session extracts that were built to improve on Matomo-style traffic totals.

```powershell
python .\lms_traffic_analyzer.py `
  .\march_2026_sessions_enriched.csv `
  --start 2026-03-01 `
  --end 2026-04-01 `
  --include-activity-launches `
  --label "March 2026 LMS Traffic Analysis" `
  --output-dir .\traffic_analysis_march_2026
```

The analyzer writes:

- `traffic_report.md`
- `traffic_summary.json`
- `activity_launch_top10.csv`
- `activity_launch_top10.sql`
- `concurrency_slots.csv`
- `time_of_day.csv`
- `top_users.csv`
- `overlapping_users.csv`

When `--include-activity-launches` is used, the launch rollup queries all launches from `Analytics.FactActivityAttempt.StartDate` in the requested window. It classifies SkillSoft with `ActivityCode LIKE 'SKIL%'` and Therapeutic Area Training with `CLN9-%` plus the curated code list from the prior manual TAT query; it does not filter down to CDSD.

## Set up `.env`

Create a local `.env` next to the scripts:

```dotenv
SQL_SERVER=sql.example.internal,1433
SQL_DATABASE=MyDatabase
SQL_USERNAME=sql_user
SQL_PASSWORD=replace_me
SQL_ENCRYPT=false
SQL_TRUST_SERVER_CERTIFICATE=false
```

## Run a one-off query

```powershell
.\run-sql.ps1 `
  -Query "SELECT TOP 10 * FROM dbo.MyTable;"
```

## Run a `.sql` file

```powershell
.\run-sql.ps1 `
  -InputFile ".\query.sql"
```

## Export to CSV

```powershell
.\run-sql.ps1 `
  -Query "SELECT TOP 100 * FROM dbo.MyTable;" `
  -AsCsv `
  -OutputFile ".\results.csv"
```

## Notes

- The script prompts for the SQL password each run instead of storing it in the command history.
- If `SQL_PASSWORD` is set in `.env`, the script uses it automatically; otherwise it prompts you.
- Set `SQL_ENCRYPT=true` if your server requires encrypted connections.
- Use `SQL_TRUST_SERVER_CERTIFICATE=true` or `-TrustServerCertificate` if the SQL Server uses TLS with a cert your machine does not trust.
- Include the port in `-Server` when needed, for example `"sql.example.internal,1433"`.
- Files containing real-person data are kept only in ignored local `*-check*` files until they are sanitized or approved for publication.
