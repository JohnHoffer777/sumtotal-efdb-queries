# SumTotal Data Tables & Joins — Working Notes (from this chat)

_Last updated: 2025-10-16 (America/Chicago)_

This note captures what we learned in this thread about the **tables/entities**, the **fields that matter**, the **critical joins**, and **how they’re used** in our workflows (searching users, mapping activities, registering, marking complete, and reporting). It’s meant to be merged with notes from other threads.

---

## 1) Data domains used

We touched three layers of the SumTotal data/application surface:

1. **Transactional DB (classic tables)** – e.g., `Person`, `TBL_TMX_ACTIVITY`.  
2. **Analytics warehouse (star schema)** – e.g., `Analytics.DimActivity`, `Analytics.FactActivityAttempt`.  
3. **OData service (entity sets)** – e.g., `/api/Activity`, `/api/Transcript`, `/api/Person` (often surfaced under `…/odata/api/...`).

In addition, REST endpoints under `…/apis/api/v1/...` (and `v2`) are used for application actions (assign, register, mark complete, progress lookup).

---

## 2) Core entities/tables and their useful fields

### A) Person (Transactional)
**Purpose:** User master record. In our tenant, the **`PersonNumber`** (empno) is the **userId** used by many REST calls.

**Key / useful fields (from the row we saw):**
- `PersonPK` (PK), `PersonGuid`
- `PersonNumber` ← **userId for APIs / GUI**
- `FullName`, `FirstName`, `LastName`, `FriendlyName`
- `SearchKey` *(often contains an email address; can be parsed when `Email` fields are missing in exports)*
- `Active`, `StatusCode`, `CompanyCd`, `CompanyName`
- Various dates: `StartDate`, `EndDate`, `BirthDate`, `CreatedDate`, `ModifiedDate`
- Misc: `ImagePath`, `InternalInd`, `URL`, etc.

**Usage in this project:**
- CSV user picker (`Person08Oct2025.csv`) sources users and provides **`PersonNumber`** to APIs.
- Name/Email filtering for operator convenience.

---

### B) Activity (Transactional & OData)
**Transactional master:** `TBL_TMX_ACTIVITY` (we referred to `Activity_PK` as the numeric **activityId**).  
**OData entities:** `Activity` (and sometimes `LearningActivity`, `ActivityCBT`, `ActivityVersion` in other contexts).  

**Useful fields:**
- **Identifiers:** `Activity_PK` (transactional), `ActivityId` or `Id` (OData), surrogate `DimActivityId` (analytics).
- **Business keys:** **`ActivityCode`** / `Code` (e.g., `SKIL_ehs_hsf_f71_sh_enus-1267000000`), `ActivityName` / `Name`.
- Status/metadata: `Active`, `ActivityPrimaryDomain`, `launchURL`.

**Usage in this project:**
- **Mapping curated Codes → ActivityId** via OData `Activity` (we auto-detect whether the field is `Code` or `ActivityCode`, and whether the ID is `ActivityId` or `Id`). Result stored in `activity_ids.json` for the GUI’s activity dropdown.
- **Activity details** lookup via `GET /apis/api/v1/activities/{activityId}`.

---

### C) Analytics layer (Reporting)
We used the **Analytics** schema for “latest taking” and counts.

#### `Analytics.DimActivity` (dimension)
- **Keys:** `DimActivityId` (surrogate key for facts), `SourceID` (back to transactional **`Activity_PK`**).
- **Fields used:** `ActivityName`, `ActivityCode`, `Active`, `ActivityPrimaryDomain`, `launchURL`.

#### `Analytics.FactActivityAttempt` (fact)
- **Grain:** One row per attempt/registration session for a user & activity.
- **Fields used:** `DimActivityId` (FK → `DimActivity`), `StartDate`, `EndDate`, `CompletionStatus`, `Score`.
- **Typical metrics in our query:**
  - Latest attempt date: `MAX(COALESCE(EndDate, StartDate))`
  - Attempts since date (e.g., `2025-01-01`): `SUM(CASE WHEN COALESCE(EndDate, StartDate) >= @SinceDate THEN 1 END)`
  - Completions (all time or since date) via `CompletionStatus = 'Completed'`

**Critical join:**
```sql
Analytics.FactActivityAttempt.DimActivityId = Analytics.DimActivity.DimActivityId
```

---

### D) Transcript / Registration (OData & REST semantics)
**OData entity:** `Transcript`  
- **Fields used:** `PersonId`, `ActivityId`, `CompletionStatus`, `CompletionDate`, `Score`.
- **Usage:** Quick verification of a user’s completion for an activity by filtering on `PersonId` and `ActivityId`.

**Related OData sets (listed for reference):** `Registration`, `RegTransaction`, `RegTransAssociation`, `RegistrationTrack`, `UserRequiredActivity`, etc.

**Important semantic distinctions:**
- **Assignment** (manager/admin action) ≠ **Registration** (enrollment/attempt). You can assign an activity without creating a registration.
- **Mark Complete** requires an existing **registration/attempt**; otherwise APIs return 400 “There is no registration/attempt record…”.

---

## 3) Critical joins & lookups (by scenario)

### Scenario: Reporting (latest date & counts since a given date)
```sql
-- Param:
DECLARE @SinceDate date = '2025-01-01';

SELECT 
    da.ActivityCode                             AS [Activity Code],
    da.DimActivityId                            AS [Activity ID],
    da.ActivityName                             AS [Activity Name],
    da.SourceID                                 AS [SourceID],
    da.launchURL                                AS [URL],
    da.Active                                   AS [Activity Active],
    da.ActivityPrimaryDomain                    AS [Activity Domain],

    MAX(COALESCE(faa.EndDate, faa.StartDate))   AS [Last Attempt Date],

    SUM(CASE WHEN COALESCE(faa.EndDate, faa.StartDate) >= @SinceDate THEN 1 ELSE 0 END)
                                               AS [Attempts Since 2025-01-01],

    SUM(CASE WHEN COALESCE(faa.EndDate, faa.StartDate) >= @SinceDate
              AND faa.CompletionStatus = 'Completed' THEN 1 ELSE 0 END)
                                               AS [Completions Since 2025-01-01],

    SUM(CASE WHEN faa.CompletionStatus = 'Completed' THEN 1 ELSE 0 END)
                                               AS [Completed Count (All Time)]
FROM Analytics.DimActivity AS da
LEFT JOIN Analytics.FactActivityAttempt AS faa
       ON faa.DimActivityId = da.DimActivityId
-- Optional filter by code list via a table variable or IN()
-- WHERE da.ActivityCode IN (…)
GROUP BY da.SourceID, da.ActivityName, da.ActivityCode, da.Active,
         da.ActivityPrimaryDomain, da.DimActivityId, da.launchURL
ORDER BY da.ActivityName;
```

### Scenario: Map curated Codes → ActivityId (for API calls)
- **OData Activity** filtered by (auto-detected) code field: `Code eq '…'` (or `ActivityCode eq '…'`).
- Extract `ActivityId` (or `Id`) + `Name` → store in `activity_ids.json`.

### Scenario: Verify completion for a user
- **OData Transcript**: `?$filter=PersonId eq {userId} and ActivityId eq {activityId}` → read `CompletionStatus`, `CompletionDate`, `Score`.

### Scenario: Register & Mark Complete (REST)
- **Register** (creates attempt/registration):
  - `PUT /apis/api/v1/users/{userId}/activities/{activityId}/register`
- **Mark complete** (requires an attempt):
  - `PATCH /apis/api/v1/users/{userId}/activities/{activityId}/user-progress` with `{ "completionStatus": 1, "endDate": <ISO> }`
- **Progress details**:
  - `GET /apis/api/v1/users/{userId}/activities/{activityId}/progress/details`

> If `PATCH …/user-progress` returns “no registration/attempt record”, first call **Register** or (for ILT) add to **Roster**.

---

## 4) Practical keys and identifiers (glossary)

- **userId** = `PersonNumber` (from `Person`), used by REST endpoints in our tenant.
- **activityId** = numeric ID (`Activity_PK` in transactional, `ActivityId`/`Id` in OData, `SourceID` in analytics dim).
- **ActivityCode** / `Code` = human-readable string key (e.g., `SKIL_ehs_hsf_f71_sh_enus-1267000000`). We maintain a curated list and auto-resolve to IDs via OData.
- **DimActivityId** = analytics surrogate key used to join to facts.

---

## 5) OData entity sets we referenced (non-exhaustive)

Under `/odata/api` (or `/odata`) we saw the following relevant sets:

- **Learning**: `Activity`, `ActivityCBT`, `ActivityVersion`, `ActivityLink`, `ActivityStatus`, `ActivityTranslation`, `Transcript`, `Registration`, `RegistrationTrack`, `RegTransaction`, `RegTransAssociation`, `UserRequiredActivity`.
- **People/Org**: `Person`, `PersonJob`, `PersonOrganization`, `UserLogin`.
- **Taxonomy/Meta**: `TaxNode`, `TaxItem`, `Dimension`, `DimensionValue`, `DeliveryMethod` …

> Exact field names can vary by entity (e.g., `Code` vs `ActivityCode`, `ActivityId` vs `Id`). Our resolver probes a sample row to pick the right fields automatically.

---

## 6) API endpoints used (actions) and their data touchpoints

- **Activity details**: `GET /apis/api/v1/activities/{activityId}` → reads the activity master (maps to Activity/TBL_TMX_ACTIVITY).
- **Assign**: `POST /apis/api/v1/assignments/activities/{activityId}/users` → assignment records; **does not** create a registration.
- **Register**: `PUT /apis/api/v1/users/{userId}/activities/{activityId}/register` → creates an attempt/registration (enables completion updates).
- **Mark complete**: `PATCH /apis/api/v1/users/{userId}/activities/{activityId}/user-progress` → updates the attempt; requires registration.  
- **Progress details**: `GET /apis/api/v1/users/{userId}/activities/{activityId}/progress/details` → reads attempt/registration details.
- **Roster (ILT)**: `PUT /apis/api/v1/roster/{activityId}/users` → add user(s) to roster; may be required before completion for ILT sessions.

---

## 7) Gotchas and environment notes

- **Path prefix**: REST endpoints in our tenant use `…/apis/api/...` (not `…/api/...`).  
- **Auth context**: Some “search” endpoints are **user-context** (401 under client-credentials). OData + admin endpoints work with client-credentials.  
- **Field name variance**: OData may expose `Code` or `ActivityCode`; ID may be `ActivityId` or `Id`. Probe or select defensively.  
- **Assignment vs Registration**: Assignment alone will not enable completion updates. Ensure registration or roster membership exists first.  
- **CSV user picker**: We rely on a current export (`Person08Oct2025.csv`) and use `PersonNumber` for API calls. `SearchKey` can be mined to display emails when no explicit email column exists.  
- **Audit trail**: Our GUI writes JSONL + raw response snapshots for every API call.

---

## 8) Quick reference: fields we actually used

| Area | Table/Entity | Fields used |
|---|---|---|
| People | `Person` | `PersonNumber` (userId), `FullName`, `FirstName`, `LastName`, `SearchKey`, `Active` |
| Activity (txn) | `TBL_TMX_ACTIVITY` | `Activity_PK` (activityId), (conceptually) `Code`, `Name`, `Active`, `launchURL`, `Domain` |
| Activity (analytics) | `Analytics.DimActivity` | `DimActivityId`, `SourceID` (→ Activity_PK), `ActivityCode`, `ActivityName`, `Active`, `ActivityPrimaryDomain`, `launchURL` |
| Attempts (analytics) | `Analytics.FactActivityAttempt` | `DimActivityId`, `StartDate`, `EndDate`, `CompletionStatus`, `Score` |
| OData | `Activity` | `Code`/`ActivityCode`, `ActivityId`/`Id`, `Name` |
| OData | `Transcript` | `PersonId`, `ActivityId`, `CompletionStatus`, `CompletionDate`, `Score` |

---

## 9) How these tables/entities are used in our workflows

1) **Operator picks a user** (from CSV export of `Person`).  
   → We pass `PersonNumber` as `userId` to APIs.

2) **Operator picks an activity** (from `activity_ids.json`, derived from OData `Activity`).  
   → We pass the numeric `ActivityId` to APIs.

3) **Actions:**  
   - **Assign** (optional) → record managerial intent/requirement.  
   - **Register** → create an attempt/registration record.  
   - **Mark complete** → update the attempt; requires registration.  
   - **Verify** → read back progress details (or query OData `Transcript`).

4) **Reporting:**  
   - Use Analytics star schema to compute “latest attempt date” and “counts since 2025-01-01” by joining `FactActivityAttempt` → `DimActivity`.

---

# SumTotal Tables and Joins Notes (Enhanced)

---

## 10) User Eligibility, Login, and Domain Analysis

This section consolidates the lessons learned from recent SQL explorations into user activity, eligibility, and domain-based tracking within the SumTotal LMS database. It focuses on identifying who is *eligible* to take training, who *actually completed* training, and how to relate these insights to organizational domains.

---

### Key Tables

| Table                                    | Field                                  | Description                                                                                      |
| ---------------------------------------- | -------------------------------------- | ------------------------------------------------------------------------------------------------ |
| **Person**                               | `PersonPK`                             | Primary key for all people in the system                                                         |
|                                          | `PersonNumber`                         | External or system-facing identifier (used as user ID); can start with `EXT-` for external users |
|                                          | `StartDate`, `EndDate`, `CreatedDate`  | Define employment and system activity window                                                     |
|                                          | `Active`, `StatusCode`                 | Define current employment state (`5` = On Leave; `6` = On Leave and Inactive)                    |
| **PERSONDOMAIN**                         | `DomainFK`, `PersonFK`                 | Maps each user to one or more domains                                                            |
| **USERLOGIN** / **USERLOGINHISTORY** / **CFR_USERLOGIN** | `PersonFK`, `UserEnabled`, `LoginDate`, `LOGACTIONTM` | Current state / login events / audited login-account mutations |
| **PERSONCOMMUNICATION**                  | `PersonFK`, `Email1`                   | Stores user email address information                                                            |

---

### Domain Membership and Login Tracking

To identify all users within a given domain and their most recent login:

```sql
DECLARE @DomainFK int = 35663;

WITH domain_members AS (
    SELECT DISTINCT pd.PersonFK
    FROM dbo.PERSONDOMAIN AS pd
    WHERE pd.DomainFK = @DomainFK
      AND pd.Deleted = 0
),
primary_email AS (
    SELECT pc.PersonFK, MAX(CASE WHEN pc.IsPrimary = 1 THEN pc.Email1 END) AS Email1
    FROM dbo.PERSONCOMMUNICATION AS pc
    GROUP BY pc.PersonFK
),
login_activity AS (
    SELECT
        h.PersonFK,
        MAX(h.LoginDate) AS MostRecentLogin,
        COUNT(*) AS ValidLoginEvents
    FROM dbo.USERLOGINHISTORY AS h
    WHERE h.Valid = 1
    GROUP BY h.PersonFK
)
SELECT
    dm.PersonFK AS [Learner UID],
    pe.Email1 AS [Email Address],
    o.Name AS [Domain Name],
    la.MostRecentLogin AS [Most Recent Login],
    COALESCE(la.ValidLoginEvents, 0) AS [Total Valid Login Events]
FROM domain_members AS dm
JOIN dbo.ORGANIZATION AS o
  ON o.OrganizationPK = @DomainFK
LEFT JOIN primary_email AS pe
  ON pe.PersonFK = dm.PersonFK
LEFT JOIN login_activity AS la
  ON la.PersonFK = dm.PersonFK
ORDER BY dm.PersonFK;
```

**Notes:**

* Use `USERLOGIN` for current enabled/login-account state, `USERLOGINHISTORY` for authentication events, and `CFR_USERLOGIN` only for audited mutations.
* Filtering out null email does not remove join duplicates; select one documented communication row per person before joining.
* A nearby administrator login can identify a candidate session, but it does not prove that person performed a later upload or import action.

---

### Quarterly Eligibility Logic

Eligibility defines whether a user was *active or eligible* to train during a specific quarter. The refined logic excludes external users and includes those on leave.

```sql
DECLARE @StartDate DATE = '2025-01-01';
DECLARE @EndDate DATE = '2025-03-31';

WITH Eligible AS (
    SELECT DISTINCT PersonPK
    FROM PERSON
    WHERE 
      PersonNumber NOT LIKE 'EXT-%' -- Exclude external users
      AND (
        StartDate <= @EndDate
        OR StartDate IS NULL
        OR CreatedDate <= @EndDate
      )
      AND (
        (EndDate IS NULL AND Active = 1)
        OR (EndDate IS NULL AND StatusCode = 5)
        OR (EndDate > @StartDate AND EndDate <= @EndDate)
      )
),
Completed AS (
    SELECT DISTINCT EmpFK
    FROM TBL_TMX_ATTEMPT
    WHERE EndDt IS NOT NULL
      AND StartDt >= @StartDate
      AND EndDt < DATEADD(DAY, 1, @EndDate)
      AND EmpFK IN (SELECT PersonPK FROM Eligible)
)
SELECT 
    (SELECT COUNT(*) FROM Completed) AS CompletedCount,
    (SELECT COUNT(*) FROM Eligible) AS EligibleCount,
    CAST(100.0 * (SELECT COUNT(*) FROM Completed) / NULLIF((SELECT COUNT(*) FROM Eligible), 0) AS DECIMAL(5,2)) AS CompletionRatePercent;
```

**Highlights:**

* Excludes `PersonNumber` values beginning with `EXT-` (external users).
* Includes active employees and those on leave (`StatusCode = 5`).
* Prevents counting completions by ineligible users with the join filter `EmpFK IN (SELECT PersonPK FROM Eligible)`.
* Uses `@StartDate` and `@EndDate` variables to enable quarter-based reusability.

---

### Multi-Quarter Query Example

You can extend the above to multiple quarters by defining a static CTE of date pairs:

```sql
WITH QuarterList AS (
  SELECT * FROM (VALUES
    ('2024-01-01', '2024-03-31'),
    ('2024-04-01', '2024-06-30'),
    ('2024-07-01', '2024-09-30'),
    ('2024-10-01', '2024-12-31')
  ) AS Q(StartDate, EndDate)
)
```

This enables flexible iteration over quarters for eligibility or completion aggregation.

---

### Monthly Completion Example

To evaluate completions within a specific month (e.g., May 2024):

```sql
WITH FilteredAttempts AS (
    SELECT 
        x.EmpFK,
        y.Code,
        x.StartDt
    FROM TBL_TMX_ATTEMPT x
    JOIN TBL_TMX_ACTIVITY y ON x.ActivityFK = y.Activity_PK
    JOIN PERSON z ON x.EmpFK = z.PersonPK
    WHERE 
        y.Active = 1
        AND z.Active = 1
        AND x.StartDt IS NOT NULL
        AND (y.Code LIKE 'test1' OR y.Code IN ('test2'))
        AND x.StartDt >= '2024-05-01'
        AND x.StartDt <  '2024-06-01'
)
SELECT 
    '2024-05-01' AS [Date From],
    '2024-05-31' AS [Date To],
    f.Code AS [Activity Code],
    COUNT(DISTINCT f.EmpFK) AS [Unique Completions]
FROM FilteredAttempts f
GROUP BY f.Code
ORDER BY f.Code;
```

---

### Observations

* `USERLOGINHISTORY` records authentication events; `CFR_USERLOGIN` records audited changes to login-account rows. They serve different purposes and are not interchangeable.
* `StatusCode` should always be checked when filtering by `Active`.
* `NULL` `StartDate` values are often external or data anomalies.
* `CreatedDate` provides a reliable fallback for user inception when `StartDate` is missing.
* Filtering by `PersonNumber NOT LIKE 'EXT-%'` consistently yields realistic population counts.

---

**Placement:**
Add this as **Section 10**, immediately before the “Appendix: Department and Activity Tracking Insights” section in your existing file.


---
**End of notes.**

---

_Last updated: 2025-10-16 10:35_

## Appendix: Department and Activity Tracking Insights

### New Insights (June 2024 – May 2025)

We built a matrix-style SQL query to analyze **unique user activity attempts** for the date range June 1, 2024 through May 30, 2025. Each row corresponds to a training activity (`Code`) and each column is a month. The value at each intersection is the number of unique users who launched that activity in that month.

This matrix can help:
- Spot trends in learning engagement over time.
- Identify popular or underused activities.
- Correlate activity spikes with campaigns, requirements, or reminders.
- Drive decisions on promoting, revising, or retiring activities.

Additionally, we joined `PersonOptional1.Text5` to associate users with departments and enable reporting by department.

### Key SQL Constructs Used
- `WITH QuarterList AS (...)`: defines a reusable date range.
- `JOIN PersonOptional1 ON PersonFK = PersonPK`: provides department info.
- `COUNT(DISTINCT EmpFK)`: counts unique participants.

### Other Useful Metrics to Analyze
- **Most accessed activities** per month.
- **Newly added activities** that show strong uptake.
- **Drop-offs**: activities used early in the year but then abandoned.
- **Departmental differences** in engagement (via `Text5`).

### Suggested Visualizations in Excel or Power BI
- Heatmaps to show activity density across months.
- Line charts showing monthly growth/decline in launches.
- Bar charts ranking most-used learning activities.

---

## Appendix: Known Fields and Relationships

### Key Fields for Reporting

| Table                  | Field              | Notes                                       |
|------------------------|--------------------|---------------------------------------------|
| `Person`              | `PersonPK`         | Primary Key                                 |
| `Person`              | `EndDate`          | Employment end date                         |
| `PersonOptional1`     | `Text5`            | Department                                  |
| `TBL_TMX_ATTEMPT`     | `EmpFK`            | FK to `Person.PersonPK`                     |
| `TBL_TMX_ATTEMPT`     | `StartDt`          | Attempt start date                          |
| `TBL_TMX_ACTIVITY`    | `Activity_PK`      | Primary Key                                 |
| `TBL_TMX_ACTIVITY`    | `Code`             | Activity identifier                         |
| `TBL_NTF_OBJSETTINGS` | `BccEmail`         | Email addresses for BCC notification        |
| `TBL_NTF_OBJSETTINGS` | `ObjectFK`         | May map to Domain or Organization           |
| `TBL_NTF_OBJSETTINGS` | `TemplateFK`       | Notification template (e.g., 139)           |

### Key Joins

| From Table            | Field       | To Table              | Field         |
|-----------------------|-------------|------------------------|---------------|
| `TBL_TMX_ATTEMPT`     | `EmpFK`     | `Person`              | `PersonPK`    |
| `TBL_TMX_ATTEMPT`     | `ActivityFK`| `TBL_TMX_ACTIVITY`    | `Activity_PK` |
| `PersonOptional1`     | `PersonFK`  | `Person`              | `PersonPK`    |
| `TBL_NTF_OBJSETTINGS` | `ObjectFK`  | Unknown (possibly Domain or Organization) |

