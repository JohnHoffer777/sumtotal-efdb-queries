# SumTotal EFDB Queries — repository inventory

Inventory date: 2026-08-28

## Purpose and current state

This repository is a working SumTotal Learn EFDB query library. It combines:

- transactional and Analytics-schema SQL;
- Python tools for interactive querying, traffic analysis, and evaluation dashboards;
- PowerShell SQL Server runners and JSON/CSV exporters;
- tenant-specific join rules and investigation guidance; and
- case-specific SQL retained as reproducible evidence.

The publication branch is maintained as a PII-free source library for `JohnHoffer777/sumtotal-efdb-queries`. The GitHub repository was public when verified on 2026-08-28, so every pushed file must be treated as publicly accessible. Source or reference files that contain real-person data are retained only as ignored local `*-check*` files until they are obfuscated or otherwise approved.

## Inventory summary

| Asset type | Count | Notes |
|---|---:|---|
| Python | 4 | One desktop app, one analysis library, one traffic analyzer, one network/SQL probe |
| Root SQL | 21 | Reusable reports plus dated investigations without embedded person data |
| Supporting SQL | 1 | Activity deep-link generator |
| PowerShell | 4 | SQL execution and dataset export helpers; one exact duplicate |
| Configuration JSON | 3 | Saved queries, table/join metadata, traffic-probe query list |
| Markdown | 14 | Repository guidance, data-model references, and reusable investigation patterns |

Generated extracts and rendered artifacts are not source inventory. They are excluded through `.gitignore`, including `outputs/`, CSV, Excel, PowerPoint, PDF, PNG, ZIP, and log files.

## Python inventory

| File | Role | Entry point | Key capabilities | Status / caution |
|---|---|---|---|---|
| `app.py` | Tkinter desktop SQL workbench | `python .\app.py` | Discovers tables, loads saved queries and join templates, runs SQL through `invoke-sql-json.ps1`, displays results, exports CSV, opens Excel, and launches analysis tools | Primary interactive interface; Windows/PowerShell oriented |
| `analysis_tools.py` | Shared analysis and GUI library | Imported by `app.py` | SkillSoft year-over-year evaluation; LMS behavior KPI, hourly, user-day, activity, org, due-date, mix, and weekly-burst query builders; narrative summaries and Tkinter result windows | Contains a hard-coded 2025 SkillSoft weekly baseline and contract date defaults; document or externalize these before general reuse |
| `lms_traffic_analyzer.py` | Command-line session/traffic analysis | `python .\lms_traffic_analyzer.py --help` | Loads one or more session CSVs, filters noise, calculates concurrency and time-of-day behavior, creates user/course rollups, optionally queries activity launches, and writes Markdown/JSON/CSV reports | Reusable, but input extracts and generated reports must remain outside Git |
| `Traffic Probe/sql_traffic_probe.py` | Timed SQL connectivity probe | `python ".\Traffic Probe\sql_traffic_probe.py" --help` | Runs small configured SQL queries on a cadence, records timings/row counts, supports dry-run and bounded cycles | Diagnostic tool; avoid high-frequency use against production |

### Python runtime dependencies

The Python code uses only the standard library plus Tkinter. No `requirements.txt` currently exists. `app.py` depends on PowerShell and `invoke-sql-json.ps1`; the traffic analyzer can also invoke that helper when activity-launch analysis is enabled.

## PowerShell and launcher inventory

| File | Purpose | Preferred use | Status / caution |
|---|---|---|---|
| `run-sql.ps1` | General SQL Server runner | Execute inline SQL or a `.sql` file; print a table or export the first result set to CSV | Primary human-facing runner |
| `invoke-sql-json.ps1` | Compact JSON query runner | Used by `app.py` and automation that expects one JSON result set | Primary application helper |
| `export-sql-dataset-json.ps1` | Multi-result-set JSON exporter | Execute a SQL file and preserve every returned result set in one JSON payload | Useful for investigations and downstream artifact builders |
| `invoke-sql-json - Copy.ps1` | Exact duplicate of `invoke-sql-json.ps1` | None | Redundant; retain until references are checked, then remove |
| `GO.bat` | Convenience launcher | Starts the desktop application | Minimal Windows-only wrapper |

All runners load connection values from the ignored local `.env`. Required keys are `SQL_SERVER`, `SQL_DATABASE`, `SQL_USERNAME`, and `SQL_PASSWORD`; TLS behavior is controlled by `SQL_ENCRYPT` and `SQL_TRUST_SERVER_CERTIFICATE`.

## SQL inventory

### Activity configuration and curriculum behavior

| File | Purpose | Primary sources | Status / caution |
|---|---|---|---|
| `active_curricula_bundled_activity_counts.sql` | Counts and profiles activities bundled into active curricula | `TBL_TMX_ACTIVITY`, `ACTLABEL` | Reusable current-state report |
| `active_training_activity_attempt_duration_extreme.sql` | Finds extreme observed attempt durations and compares active vs. absolute maxima | `FactActivityAttempt`, `DimActivity`, `TBL_TMX_ACTIVITY` | Anomaly diagnostic; elapsed duration can differ from wall-clock time |
| `active_training_activity_configured_duration_by_type.sql` | Summarizes configured duration for active activities by type | `DimActivity`, `TBL_TMX_ACTIVITY` | Reusable current-state report |
| `active_training_activity_configured_duration_top.sql` | Lists longest configured durations for active activities | `DimActivity`, `TBL_TMX_ACTIVITY` | Reusable current-state report |
| `curriculum_child_reregistration_cases.sql` | Identifies repeated child-activity registrations under active curricula | `FactActivityAttempt`, `FactActivityAttemptRequired`, activity tables | Investigation/report query |
| `SupportFiles/Actvity_Deeplink.sql` | Generates learner-facing SumTotal deep links for activities | `TBL_TMX_ACTIVITY` | Reusable; filename contains the historical `Actvity` typo |

### People, lifecycle, hierarchy, and access

| File | Purpose | Primary sources | Status / caution |
|---|---|---|---|
| `gilead_lms_security_role_access_audit.sql` | Original role-assignment access lifecycle report | `PERSONDOMAIN`, `CFR_PERSONDOMAIN`, roles, organizations, users | Superseded by the v2 query; retain as investigation history |
| `gilead_lms_security_role_access_audit_v2.sql` | Refined current-role and audited grant/revoke/reinstate report | Same role/domain/audit sources | Preferred Gilead audit query; internal security content implies private repository |
| `promotion_journey_cohort_analysis.sql` | Builds a reproducible 25-person promotion and early-training cohort | Current/audited person relations, person profile, attempts | Analytical sample; review output/privacy assumptions before reuse |
| `weekly_leavers_by_department_2026_to_date.sql` | Counts distinct people with `Person.EndDate` by ISO week and department | `Person`, `PersonOptional1` | Current reusable report; starts at 2026-01-01 and runs through database current date |

### Sessions, usage, and traffic

| File | Purpose | Primary sources | Status / caution |
|---|---|---|---|
| `april_2026_session_extract.sql` | Sessionizes login events with a 30-minute gap and enriches sessions with attempt activity | `USERLOGINHISTORY`, `DimEmployee`, `FactActivityAttempt` | Dated extraction query; parameterize dates for general reuse |

Additional traffic SQL is generated dynamically by `analysis_tools.py` and `lms_traffic_analyzer.py`.

### PJ, PRG, and SPN reporting

| File | Purpose | Primary sources | Status / caution |
|---|---|---|---|
| `pj_audience_due_days_last_year_detail.sql` | Returns PJ activity-to-audience due-day settings | Activity and audience requirement tables | Hard-coded 2025-06-15 to 2026-06-15 window |
| `pj_audience_due_days_last_year_summary.sql` | Summarizes due-day patterns and dominant settings per PJ activity | Same audience sources | Hard-coded annual window |
| `pj_bolus_timing_last_year_detail.sql` | Details learner timing relative to each PJ activity's first observed start | Activity and attempt facts | Hard-coded annual window; observed-start lens |
| `pj_bolus_timing_last_year_summary.sql` | Summarizes the observed-start timing distribution | Activity and attempt facts | Hard-coded annual window; observed-start lens |
| `pj_bolus_completion_timing_last_year_summary.sql` | Summarizes timing relative to first qualifying activity completion | Activity and attempt facts | Hard-coded annual window; completion lens |
| `pj_bolus_createdate_completion_timing_last_year_detail.sql` | Details first learner completions relative to activity creation date | Activity and attempt facts | Hard-coded annual window; creation-date lens |
| `pj_bolus_createdate_completion_timing_last_year_summary.sql` | Summarizes creation-to-completion timing | Activity and attempt facts | Hard-coded annual window; creation-date lens |
| `pj_prg_spn_most_recent_completion_counts_by_current_user_status.sql` | Counts each learner's most recent pre-report completion per PJ/PRG/SPN activity, split by current user status | Person, activities, Analytics attempts/employees | Reusable report with explicit current-status interpretation |

### Focused investigations

| File | Purpose | Primary sources | Status / caution |
|---|---|---|---|
| `waiver_summary_null_investigation.sql` | Original waiver category and missing-code investigation | Analytics and transactional/audit attempt/activity sources | Exploratory predecessor |
| `waiver_summary_null_investigation_v2.sql` | Placeholder for a corrected transactional version | None | One-line stub; do not run or treat as complete |
| `waiver_summary_null_investigation_final.sql` | Final 2020–2025 waiver summary and missing activity-code investigation | Transactional attempts and current/audited activities | Preferred waiver query; fixed historical date window |

## Configuration and reference material

| File or area | Role | Status / caution |
|---|---|---|
| `saved_queries.json` | Saved snippets displayed by the desktop workbench | Useful starter queries; validate column names against the connected tenant before relying on them |
| `sumtotal_config.json` | Curated tables, key mappings, join templates, and join rules | Core app metadata |
| `Traffic Probe/sql_traffic_probe_queries.json` | Enabled probe queries for timed connectivity tests | Keep queries lightweight |
| `schema_clean.xml`, `schema_fixed.xml` | Historical schema/domain artifacts | Review whether internal schema metadata may be published |
| `PROJECT_MEMORY.md` | Entry point for durable tenant-specific rules | Canonical |
| `SupportFiles/query_reasoning_framework.md` | Business question → metric/audience/grain/source/validation framework | Canonical |
| `SupportFiles/sumtotal_data_model_reference.md` | Cross-layer data model reference | Canonical |
| `SupportFiles/query_design_best_practices.md` | Date, join, aggregation, and QA practices | Canonical |
| `SupportFiles/user_lifecycle_and_org_structure.md` | Employment, audience, and org rules | Canonical |
| `SupportFiles/user_population_and_import_anomaly_investigations.md` | Account spike, onboarding, import, and attribution playbook | Canonical |
| `SupportFiles/learning_activity_and_performance_patterns.md` | Attempts, completions, due items, and performance patterns | Canonical |
| `SupportFiles/content_integrity_and_link_audit_patterns.md` | Activity metadata, owner, and URL checks | Canonical |
| `SupportFiles/sumtotal_tables_joins_notes_UPDATED.md` and `... (1).md` | Legacy combined notes | Exact duplicates as of this inventory; consolidate after confirming no external dependency |
| Local `*-check*` files | Useful source/reference material awaiting PII review | Ignored by Git and intentionally absent from the publication branch |

## Data and source conventions already established

- Use base tables for current state and `CFR_` tables for audited mutations.
- `USERLOGINHISTORY` records authentication events; it is not an application-action audit.
- `PersonOptional1.PersonFK = Person.PersonPK` is the validated tenant join.
- `Person.CreatedDate` is provisioning; `Person.StartDate` is onboarding; `Person.EndDate` is the termination/leaver event.
- Deduplicate relationship and event tables to the intended business grain before counting people.
- Prefer half-open date windows: `>= start` and `< endExclusive`.
- Keep account status, employment eligibility, login enablement, login activity, and learning engagement as separate measures.

See `PROJECT_MEMORY.md` for the full set of current rules.

## Git and publication controls

### Intended Git contents

Commit:

- Python, SQL, PowerShell, JSON configuration, Markdown guidance, and deliberately retained schema/reference files.

Do not commit:

- `.env` or any credentials;
- report outputs and extracts;
- CSV, Excel, PowerPoint, PDF, PNG, ZIP, log, NDJSON, or temporary files; or
- conversation-specific artifact-builder working folders under `outputs/`.
- local `*-check*` files that are awaiting PII review or obfuscation.

### Publication rules

1. Treat every push to `sumtotal-efdb-queries` as a public publication and run the PII/content review first.
2. Never commit report extracts or source files containing actual names, email addresses, employee numbers, person keys, or equivalent identifiers.
3. Rename locally useful PII-bearing files with `-check` before the extension; `.gitignore` keeps them outside Git.
4. Obfuscate a quarantined file only after confirming which structure and examples remain useful.
5. Resolve redundant files:
   - `invoke-sql-json - Copy.ps1`;
   - the duplicate `sumtotal_tables_joins_notes_UPDATED` Markdown file; and
   - the one-line `waiver_summary_null_investigation_v2.sql` stub.
6. Add a license and contribution policy appropriate for an internal/private codebase.
7. Add smoke tests for Python syntax, JSON parsing, PowerShell parsing, and query-file completeness.

## Recommended maintenance backlog

1. Move fixed date windows to named parameters at the top of each report query.
2. Replace hard-coded people and input rosters with parameter tables or ignored local input files.
3. Add a query header standard: purpose, grain, source tables, date semantics, expected result sets, and validation checks.
4. Separate reusable reports from case investigations into `queries/` and `investigations/` directories after the baseline commit.
5. Add lightweight automated checks without requiring live database access.
6. Keep reusable findings in the canonical support guides rather than only in dated investigation reports.
