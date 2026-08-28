# User Population and Import-Anomaly Investigations

> Canonical playbook for explaining changes in LMS user counts and separating real onboarding, account provisioning, eligibility, and actual usage.

Last validated against the CRG SumTotal tenant: **2026-07-22**.

## Purpose

Use this guide when a stakeholder asks questions such as:

- Did onboarding increase?
- Why did the active-user count jump?
- Was there a bulk load, reporting problem, or LMS glitch?
- Are the additional accounts real employees, merely enabled accounts, or people who actually used the LMS?

The central rule is: **never report an unqualified “active user” count**. State the population, event, time window, grain, and status rule.

## 1) Definitions that must not be conflated

| Term | Defensible definition | Primary evidence |
|---|---|---|
| Account created | A new `Person` row was provisioned | `Person.CreatedDate` |
| Domain member | A distinct person has a current, non-deleted domain relationship | `PERSONDOMAIN.DomainFK`, `Deleted`, `PersonFK` |
| Active-flag account | Current `Person` row with `Active = 1` | `Person.Active`, `Person.Deleted` |
| Employment-eligible person | Meets the documented start/end/status policy as of a date | `StartDate`, `EndDate`, `StatusCode`, `Active` |
| Login-enabled account | At least one current login row is enabled | `USERLOGIN.UserEnabled` |
| Monthly active user | A distinct person with a valid login during the window | `USERLOGINHISTORY.PersonFK`, `LoginDate`, `Valid` |
| Engaged learner | A distinct person with a launch, attempt, registration, or completion in the window | Relevant activity fact/event table |
| Onboarded/new starter | A person whose employment start date falls in the window | `Person.StartDate` |

`Person.CreatedDate` is provisioning, not hiring. `Active = 1` is an account flag, not evidence of employment or use. `UserEnabled = 1` means the account can authenticate, not that it has authenticated.

When `StartDate` is null, report a separate count. Do not silently treat it as either eligible or ineligible. If the business rule permits `CreatedDate` as a fallback, label that as a separate, explicit policy.

## 2) Known cardinality and source hazards

- `PERSONDOMAIN` is not person-grain. A person can have multiple current rows because of roles or other relationship detail, and the table also contains deleted/history rows. Build a `SELECT DISTINCT PersonFK` set or use `EXISTS` before counting people.
- `USERLOGIN` is not guaranteed to have one current row per person. Aggregate to `PersonFK` before joining it to a person-grain audience.
- Every table beginning `CFR_` in this tenant is an audit-history table, not a current-state synonym. Use the matching non-`CFR_` table for current state and the `CFR_` table for mutation history.
- `CFR_` audit rows contain `Tbl_Pk`, `LOGACTION`, `LOGACTIONBY`, `LOGACTIONTM`, and `TxnID`, followed by a copy of the affected business row. Expect repeated versions and count distinct business keys or transactions deliberately.
- `USERLOGINHISTORY` is event-grain. Use `COUNT(DISTINCT PersonFK)` for people and `COUNT(*)` only when the metric is explicitly login events.
- `PERSONCOMMUNICATION` may contain multiple communication rows. Select one documented primary row before joining.
- `ORGANIZATION.PersonCount` is a cached or operational field, not a validated headcount. Never use it without reconciling it to distinct current domain members.
- `PersonOptional1` joins through `PersonOptional1.PersonFK = Person.PersonPK` in this tenant.
- A current-domain-member historical trend is survivor-biased: it excludes people later removed from the domain. Use snapshots or temporal/audit data for a true historical headcount.

Always publish both the raw relationship-row count and the distinct-person count during validation. A large gap is evidence of join multiplication, not population growth.

## 3) Investigation workflow

### Step 1: Pin the scope

Document:

- exact `DomainFK` and domain name;
- database `GETDATE()` and timezone interpretation;
- as-of date and half-open analysis window;
- whether deleted relationships, external accounts, leave statuses, null start dates, and future starters are included;
- which meaning of “active” the stakeholder saw.

Do not identify a domain with `LIKE '%CRG%'` in the final population query. Resolve the exact key first.

### Step 2: Build a population funnel

Count the following at distinct-person grain:

1. current domain members;
2. current, non-deleted `Person` records;
3. `Active = 1` accounts;
4. strict employment-eligible people;
5. login-enabled accounts;
6. people with valid logins in the requested window.

The differences between stages explain most apparent discrepancies.

### Step 3: Compare independent event series

Trend these separately:

- `Person.CreatedDate` — account provisioning;
- `Person.StartDate` — employee onboarding;
- `PERSONDOMAIN.CreatedDate` — domain assignment;
- `USERLOGIN.CreatedDate` — current login-account provisioning;
- `CFR_USERLOGIN.LOGACTIONTM` — audited login-account mutations;
- `USERLOGINHISTORY.LoginDate` — actual authentication;
- launch/attempt timestamps — actual learning activity.

A provisioning spike with no matching start-date, login, or learning-activity spike is not evidence of increased onboarding or adoption.

### Step 4: Make the time comparison fair

For a partial month, compare each month through the same elapsed day. Do not compare July 1–22 with all of June without labeling the mismatch. Use closed-lower/open-upper windows: `>= @Start` and `< @EndExclusive`.

Preserve both:

- raw current-period count; and
- current-period count excluding the suspected cohort.

### Step 5: Locate the discontinuity

Group new accounts by:

- day;
- hour or five-minute bucket;
- `CreatedBy`;
- domain relationship creation time;
- import/interface job.

A large, tightly clustered cohort from one service account is strong evidence of a batch operation.

### Step 6: Profile the suspicious cohort

At minimum, calculate:

- distinct people and distinct `PersonNumber` values;
- `Active`, `Deleted`, `StatusCode`, and login-enabled distributions;
- null, past, and future `StartDate`/`EndDate` buckets;
- missing company/org attributes;
- ever-logged-in count;
- duplicate login rows;
- current domain and role counts;
- attempts, launches, or completions since creation.

Do not expose names or employee IDs in an executive summary unless a person-level remediation list was requested.

### Step 7: Confirm the operational cause

Correlate database timestamps and `CreatedBy` with import notifications, interface-monitoring messages, job logs, or change tickets. Distinguish:

- an intentional and valid bulk load;
- an intentional load with bad/defaulted attributes;
- a retry or duplicate load;
- a reporting query that multiplies rows;
- a spontaneous application defect.

Database evidence can prove that a batch occurred, but it cannot prove that the batch population was authorized. It may also identify only the service account that executed the batch. Confirm the human submitter through import-submission metadata or application/web request logs before attributing the upload, and confirm intent with the import owner before deactivating or deleting accounts.

### Audit identity versus human uploader

Use this evidence ladder when a stakeholder asks who uploaded a file:

1. Use the relevant `CFR_` tables to establish the mutation window, action, transaction, and execution identity.
2. Determine whether `LOGACTIONBY` is a human account or a service principal by joining the matching base identity records.
3. Correlate the exact job start with `USERLOGINHISTORY` and administrative roles to identify sessions that could have submitted it.
4. Treat a nearby login as a candidate only. A login proves authentication, not the upload action, and a session may remain active across multiple jobs.
5. Require data-import submission metadata or application/web logs that tie a person or session ID to the upload/run request before reporting a confirmed uploader.

### Step 8: Quantify impact and state confidence

Report:

- suspicious cohort size;
- number currently counted by the stakeholder’s active rule;
- count with actual login/activity evidence;
- active count with and without the cohort;
- relative uplift: `cohort / count_without_cohort`;
- whether the conclusion is observed, inferred, or awaiting owner confirmation.

## 4) Reusable SQL patterns

### 4.1 Current population funnel

```sql
DECLARE @DomainFK int = 28;
DECLARE @AsOf datetime2 = GETDATE();
DECLARE @UsageStart datetime2 = DATEADD(day, -30, @AsOf);

WITH domain_members AS (
    SELECT DISTINCT pd.PersonFK
    FROM dbo.PERSONDOMAIN AS pd
    WHERE pd.DomainFK = @DomainFK
      AND pd.Deleted = 0
),
login_state AS (
    SELECT
        ul.PersonFK,
        MAX(CASE WHEN ul.UserEnabled = 1 THEN 1 ELSE 0 END) AS AnyLoginEnabled,
        MAX(ul.LastLoginDate) AS LastLoginDate,
        COUNT(*) AS LoginRowCount
    FROM dbo.USERLOGIN AS ul
    GROUP BY ul.PersonFK
),
recent_login AS (
    SELECT DISTINCT h.PersonFK
    FROM dbo.USERLOGINHISTORY AS h
    WHERE h.Valid = 1
      AND h.LoginDate >= @UsageStart
      AND h.LoginDate <  @AsOf
)
SELECT
    COUNT(*) AS CurrentDomainMembers,
    SUM(CASE WHEN p.Deleted = 0 AND p.Active = 1 THEN 1 ELSE 0 END) AS ActiveFlagAccounts,
    SUM(CASE WHEN p.Deleted = 0
                  AND p.Active = 1
                  AND p.StartDate IS NOT NULL
                  AND p.StartDate <= @AsOf
                  AND (p.EndDate IS NULL OR p.EndDate > @AsOf)
             THEN 1 ELSE 0 END) AS StrictEmploymentEligible,
    SUM(CASE WHEN p.StartDate IS NULL THEN 1 ELSE 0 END) AS NullStartDate,
    SUM(CASE WHEN ls.AnyLoginEnabled = 1 THEN 1 ELSE 0 END) AS LoginEnabled,
    SUM(CASE WHEN rl.PersonFK IS NOT NULL THEN 1 ELSE 0 END) AS LoggedInDuringWindow,
    SUM(CASE WHEN ls.LoginRowCount > 1 THEN 1 ELSE 0 END) AS PeopleWithMultipleLoginRows
FROM domain_members AS dm
JOIN dbo.PERSON AS p
  ON p.PersonPK = dm.PersonFK
LEFT JOIN login_state AS ls
  ON ls.PersonFK = p.PersonPK
LEFT JOIN recent_login AS rl
  ON rl.PersonFK = p.PersonPK;
```

### 4.2 Comparable partial-month onboarding and provisioning

```sql
DECLARE @DomainFK int = 28;
DECLARE @ThisMonth date = DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1);
DECLARE @EndExclusive date = DATEADD(day, DAY(GETDATE()), @ThisMonth);

WITH n AS (
    SELECT TOP (12)
        ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) - 1 AS i
    FROM sys.all_objects
),
months AS (
    SELECT
        DATEADD(month, -i, @ThisMonth) AS MonthStart,
        DATEADD(day, DAY(GETDATE()), DATEADD(month, -i, @ThisMonth)) AS ComparableEndExclusive
    FROM n
),
current_members AS (
    SELECT DISTINCT pd.PersonFK
    FROM dbo.PERSONDOMAIN AS pd
    WHERE pd.DomainFK = @DomainFK
      AND pd.Deleted = 0
)
SELECT
    CONVERT(char(7), m.MonthStart, 120) AS MonthKey,
    COUNT(DISTINCT CASE
        WHEN p.CreatedDate >= m.MonthStart
         AND p.CreatedDate <  m.ComparableEndExclusive
        THEN p.PersonPK END) AS AccountsCreated,
    COUNT(DISTINCT CASE
        WHEN p.StartDate >= m.MonthStart
         AND p.StartDate <  m.ComparableEndExclusive
        THEN p.PersonPK END) AS EmploymentStarts
FROM months AS m
CROSS JOIN current_members AS cm
JOIN dbo.PERSON AS p
  ON p.PersonPK = cm.PersonFK
GROUP BY m.MonthStart
ORDER BY m.MonthStart;
```

This template is useful for recent anomaly triage, but it uses current membership and therefore is not a true historical population snapshot.

### 4.3 Find batch-shaped account-creation spikes

```sql
DECLARE @DomainFK int = 28;
DECLARE @Start datetime2 = DATEADD(month, -12, GETDATE());

SELECT
    CONVERT(date, p.CreatedDate) AS CreatedDay,
    p.CreatedBy,
    COUNT(DISTINCT p.PersonPK) AS PeopleCreated,
    SUM(CASE WHEN p.StartDate IS NULL THEN 1 ELSE 0 END) AS NullStartDate,
    SUM(CASE WHEN p.StatusCode IS NULL THEN 1 ELSE 0 END) AS NullStatus,
    SUM(CASE WHEN NULLIF(LTRIM(RTRIM(p.CompanyCd)), '') IS NULL
                  AND NULLIF(LTRIM(RTRIM(p.CompanyName)), '') IS NULL
             THEN 1 ELSE 0 END) AS BlankCompany
FROM dbo.PERSON AS p
WHERE p.CreatedDate >= @Start
  AND EXISTS (
      SELECT 1
      FROM dbo.PERSONDOMAIN AS pd
      WHERE pd.PersonFK = p.PersonPK
        AND pd.DomainFK = @DomainFK
        AND pd.Deleted = 0
  )
GROUP BY CONVERT(date, p.CreatedDate), p.CreatedBy
ORDER BY PeopleCreated DESC, CreatedDay DESC;
```

For the top day, regroup `CreatedDate` into five-minute buckets and compare the timestamps with import-job notifications.

### 4.4 Compare actual login use over equivalent windows

```sql
DECLARE @DomainFK int = 28;
DECLARE @CurrentStart date = DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1);
DECLARE @CurrentEndExclusive date = DATEADD(day, DAY(GETDATE()), @CurrentStart);
DECLARE @PriorStart date = DATEADD(month, -1, @CurrentStart);
DECLARE @PriorEndExclusive date = DATEADD(day, DAY(GETDATE()), @PriorStart);

WITH members AS (
    SELECT DISTINCT pd.PersonFK
    FROM dbo.PERSONDOMAIN AS pd
    WHERE pd.DomainFK = @DomainFK
      AND pd.Deleted = 0
)
SELECT
    'Current comparable period' AS Period,
    COUNT(DISTINCT h.PersonFK) AS DistinctLoginUsers
FROM dbo.USERLOGINHISTORY AS h
JOIN members AS m ON m.PersonFK = h.PersonFK
WHERE h.Valid = 1
  AND h.LoginDate >= @CurrentStart
  AND h.LoginDate <  @CurrentEndExclusive
UNION ALL
SELECT
    'Prior comparable period',
    COUNT(DISTINCT h.PersonFK)
FROM dbo.USERLOGINHISTORY AS h
JOIN members AS m ON m.PersonFK = h.PersonFK
WHERE h.Valid = 1
  AND h.LoginDate >= @PriorStart
  AND h.LoginDate <  @PriorEndExclusive;
```

### 4.5 Reconstruct a batch actor and candidate administrator sessions

```sql
DECLARE @JobStart datetime2 = '2026-07-17T09:14:02';
DECLARE @AuditEnd datetime2 = DATEADD(hour, 1, @JobStart);
DECLARE @LoginLookbackMinutes int = 120;

-- What identity executed the audited person mutations?
SELECT
    cp.LOGACTIONBY AS ExecutionIdentity,
    cp.LOGACTION,
    COUNT(*) AS AuditRows,
    COUNT(DISTINCT cp.PersonPK) AS People,
    COUNT(DISTINCT cp.TxnID) AS Transactions,
    MIN(cp.LOGACTIONTM) AS FirstMutation,
    MAX(cp.LOGACTIONTM) AS LastMutation
FROM dbo.CFR_PERSON AS cp
WHERE cp.LOGACTIONTM >= @JobStart
  AND cp.LOGACTIONTM <  @AuditEnd
GROUP BY cp.LOGACTIONBY, cp.LOGACTION
ORDER BY FirstMutation;

-- Which currently privileged users authenticated shortly before the job?
WITH candidate_logins AS (
    SELECT
        h.PersonFK,
        p.FullName,
        ul.UserName,
        r.Role_Name,
        h.LoginDate,
        h.ClientIP,
        h.SessionID,
        ROW_NUMBER() OVER (
            PARTITION BY h.PersonFK
            ORDER BY h.LoginDate DESC
        ) AS rn
    FROM dbo.USERLOGINHISTORY AS h
    JOIN dbo.USERLOGIN AS ul
      ON ul.PersonFK = h.PersonFK
    JOIN dbo.PERSON AS p
      ON p.PersonPK = h.PersonFK
    LEFT JOIN dbo.IWC_ROLE AS r
      ON r.Role_PK = ul.CurrentRoleFK
    WHERE h.Valid = 1
      AND h.LoginDate >= DATEADD(minute, -@LoginLookbackMinutes, @JobStart)
      AND h.LoginDate <= @JobStart
      AND r.Role_Name = 'System - Administrator'
)
SELECT
    FullName,
    UserName,
    Role_Name,
    LoginDate,
    DATEDIFF(second, LoginDate, @JobStart) AS SecondsBeforeJob,
    ClientIP,
    SessionID
FROM candidate_logins
WHERE rn = 1
ORDER BY LoginDate DESC;
```

The second query is a candidate screen only: `USERLOGIN.CurrentRoleFK` is current state, and `USERLOGINHISTORY` proves authentication rather than a specific upload action. Confirm attribution with a request/submission log keyed to the session or user.

## 5) Interpretation matrix

| Pattern | Likely interpretation |
|---|---|
| Created accounts, starts, logins, and attempts all rise | Plausible real onboarding/adoption increase |
| Created accounts rise; starts and usage do not | Provisioning or bulk-import increase |
| Active flags rise; created accounts do not | Status update, reactivation, or query-definition change |
| Relationship rows rise; distinct people do not | Join multiplication, role assignment, or duplicate relationships |
| Login users rise; account/start counts do not | Increased use by the existing population |
| Cached org count disagrees with distinct current members | Do not use the cached count as headcount |
| Cohort is timestamp-clustered, one `CreatedBy`, and incomplete | Batch load; validate intent and defaults |

## 6) CRG case study retained as project memory

Snapshot date: **2026-07-22**. Domain: **CRG (`DomainFK = 28`)**.

Observed evidence:

- 1,191 CRG accounts had been created through July 22, compared with 137 through June 22.
- 1,051 distinct CRG people were created on July 17; 1,050 were created between 09:14 and 09:31.
- Current `PERSON` rows and all 1,050 audited insert transactions were executed by `tmbatchimportuser`.
- 1,048 were marked active and 1,048 were login-enabled in the current `USERLOGIN` table.
- 1,050 had null `StartDate` and null `StatusCode`; all 1,051 had blank company data.
- None had ever logged in at the time of the investigation.
- Removing the July 17 cohort left 140 July account creations, essentially the same as June’s 137 through the comparable day.
- Employment starts were 154 through July 22 versus 179 through June 22.
- Distinct valid login users were 3,794 through July 22 versus 3,941 through June 22.
- Import-notification emails confirmed two `MOSAIC DATA IMPORT Manual` jobs completed with warnings during the matching period.
- The first job ran from 09:14:02 to 09:32:08 UTC; the second ran from 09:44:02 to 09:53:03 UTC.
- The second job produced no rows in `CFR_PERSON`, `CFR_PERSONDOMAIN`, or `CFR_USERLOGIN` during its run window; the observed user-count impact came from the first job.
- `tmbatchimportuser` is built-in person `-5`, a disabled service principal with no login history; it is the execution identity, not a human uploader.
- A system administrator authenticated shortly before the first job began. This made that session a possible uploader lead, but the database did not contain a request/action record that directly tied the session to either upload.

Population-cardinality checks from the same snapshot:

- `ORGANIZATION.PersonCount` for CRG: 107,564 — not suitable as validated headcount.
- current, non-deleted `PERSONDOMAIN` rows: 79,896;
- current distinct domain members: 28,526;
- current distinct active-flag members: 5,887;
- active members from the July 17 cohort: 1,048.

Interpretation retained for future comparison:

- There was no evidence of a genuine July onboarding or usage surge.
- The active-account increase was explained by a manual import whose records were mostly missing employment attributes.
- The import was operationally initiated, so it should not be described as a spontaneous LMS defect.
- The human uploader was not conclusively established from row audits or login history. Application or import-submission logs would be required for attribution.
- Whether the imported population was intended remained an owner-confirmation question; investigation evidence alone did not authorize account removal.
- Excluding the cohort would have reduced the snapshot active count from 5,887 to 4,839. The cohort represented a 21.7% uplift relative to that count-without-cohort baseline.

## 7) Final reporting checklist

- [ ] “Active user” is explicitly defined.
- [ ] Exact domain key, as-of timestamp, and timezone are stated.
- [ ] Raw rows and distinct people are both shown.
- [ ] `PERSONDOMAIN`, login, and communication sources are deduplicated before person-level joins.
- [ ] Account creation, employment start, enabled status, login, and learning activity are reported separately.
- [ ] Partial periods use equivalent elapsed windows.
- [ ] Null lifecycle and org fields are profiled.
- [ ] Spike day, timestamp bucket, and `CreatedBy` are checked.
- [ ] Current-state measures use base tables; `CFR_` tables are used only for audited mutations.
- [ ] Service execution identity is not reported as the human uploader.
- [ ] Operational notifications or job logs are correlated when available.
- [ ] The suspected cohort’s impact is shown with and without the cohort.
- [ ] Observations, inferences, and pending owner confirmation are clearly separated.
- [ ] No destructive remediation is performed until the import population is validated.

## Related guides

- `user_lifecycle_and_org_structure.md` — eligibility and audience rules.
- `query_design_best_practices.md` — grain, dates, joins, and validation.
- `query_reasoning_framework.md` — route the business question to the right evidence.
- `sumtotal_data_model_reference.md` — entities, keys, and cardinality cautions.
- `learning_activity_and_performance_patterns.md` — launches, attempts, and completion evidence.
- `../checklist.md` — session and concurrency investigation workflow.
