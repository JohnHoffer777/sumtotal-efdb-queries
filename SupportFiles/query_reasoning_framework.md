# query_reasoning_framework.md

> How to reason from a business question → data model → query structure → interpretation.  
> This is the playbook for turning analytics requests into reliable, reusable SQL.

---

## Purpose

Provide a **structured thinking process** for analysts and developers writing SumTotal queries.  
It ensures consistency between intent (“what are we measuring?”) and implementation (“what do we join?”).

Each question pattern below lists:
- the **core data entities** required,
- **recommended grain**,
- **relevant companion guide**,
- and an **example outcome SQL** concept.

---

## Contents
1. Reasoning ladder  
2. Core question categories  
3. Table of business question patterns  
4. Common reasoning templates (SQL skeletons)  
5. Validation and interpretation notes  
6. References to other project files

---

## 1) Reasoning Ladder

| Step | Question | Deliverable |
| ---- | --------- | ------------ |
| **1** | What is being asked? | Define metric (e.g., completion rate, compliance rate). |
| **2** | Who is in scope? | Build the `audience` (see lifecycle guide). |
| **3** | What data layer answers it? | Choose transactional, analytics, or OData. |
| **4** | What is the correct grain? | Per person, per month, per division, etc. |
| **5** | How should results be aggregated? | Use correct ratio math (see design best practices). |
| **6** | How will the output be validated? | Define spot-checks, expected row counts, and exceptions. |

---

## 2) Core Question Categories

| Category | Description |
| --------- | ----------- |
| **Learning Performance** | Attempts, completions, curriculum metrics. |
| **Compliance / Due Tracking** | Required learning completion status over time. |
| **Audience & Lifecycle** | Employment, org, and eligibility logic. |
| **Operational Investigation** | Current state, audited mutations, batch execution identity, and human attribution. |
| **Content Integrity** | Course metadata and ownership health. |
| **Trend & Timing** | Activity over time, time-to-complete, monthly KPIs. |

---

## 3) Business Question Patterns ✅ **(Expanded)**

| Question | Data Path | Grain | Key Fields | Relevant Guide(s) |
| ---------- | ---------- | ----- | ------------ | ------------------ |
| **“What’s the completion rate for a given course or curriculum?”** | `FactActivityAttempt` → `DimActivity` | Activity × Person | `CompletionStatus`, `Score` | `learning_activity_and_performance_patterns.md` |
| **“How soon after hire do employees complete their first training?”** | `Person.StartDate` + `FactActivityAttempt.EndDate` | Person | `StartDate`, `EndDate` | `learning_activity_and_performance_patterns.md` |
| **“Who is overdue on required training this month?”** | `FactActivityDueException` + `Audience` | Person × Month | `RequirementStatus`, `DueDate` | `learning_activity_and_performance_patterns.md` |
| **“What’s monthly compliance by division for my org?”** | `Audience` → `FactActivityDueException` → `DimActivity` | Division × Month | `RequirementStatus`, `DueDate`, `DimEmployeeId` | `learning_activity_and_performance_patterns.md` + `user_lifecycle_and_org_structure.md` |
| **“What is the overall compliance rate across all months?”** | `scored` CTE rollup per employee | Division | `OverdueCount`, `CompletedCount` | `query_design_best_practices.md` |
| **“Which activities should be archived or reassigned an owner?”** | `TBL_TMX_ACTIVITY` → `DimEmployee (owner)` | Activity | `Active`, `LastUpdateDate`, `OwnerEmployeeSourceId` | `content_integrity_and_link_audit_patterns.md` |
| **“How many learners are subscribed (provider) vs. completed (LMS)?”** | Provider subscription tables + `FactActivityAttempt` | Person × Provider | `SubscriptionDate`, `CompletionStatus` | `learning_activity_and_performance_patterns.md` |
| **“What content has broken or off-domain launch links?”** | `TBL_TMX_ACTIVITY.launchURL` | Activity | `launchURL` | `content_integrity_and_link_audit_patterns.md` |
| **“Who is included in the current compliance audience?”** | `Person` + `PersonOptional1` | Person | `Active`, `StartDate`, `EndDate`, `Division` | `user_lifecycle_and_org_structure.md` |
| **“Who uploaded or ran this import?”** | matching `CFR_` audits + job evidence + `USERLOGINHISTORY` + application/import logs | Transaction / request | `LOGACTIONBY`, `LOGACTIONTM`, `TxnID`, `SessionID` | `user_population_and_import_anomaly_investigations.md` |

---

## 4) Common Reasoning Templates (SQL Skeletons)

### 4.1 Learning performance
```sql
WITH audience AS (
  SELECT PersonPK, PersonNumber
  FROM dbo.Person
  WHERE Active = 1
),
attempts AS (
  SELECT EmpFK, CompletionStatus
  FROM Analytics.FactActivityAttempt
  WHERE DimActivityId = @DimActivityId
)
SELECT
  COUNT(DISTINCT a.PersonPK) AS Learners,
  SUM(CASE WHEN fa.CompletionStatus = 'Completed' THEN 1 ELSE 0 END) AS Completed,
  CAST(SUM(CASE WHEN fa.CompletionStatus = 'Completed' THEN 1 ELSE 0 END) AS decimal(9,4))
   / NULLIF(COUNT(DISTINCT a.PersonPK),0) AS CompletionRate
FROM audience a
LEFT JOIN attempts fa ON fa.EmpFK = a.PersonPK;
4.2 Monthly compliance
sql

WITH audience AS (...),
due AS (...), -- FactActivityDueException
scored AS (
  SELECT a.PersonPK, d.MonthKey,
         SUM(CASE WHEN d.StatusLabel='Completed' THEN 1 ELSE 0 END) AS Completed,
         SUM(CASE WHEN d.StatusLabel IN ('Completed','Overdue') THEN 1 ELSE 0 END) AS Total
  FROM due d
  JOIN audience a ON a.PersonPK = d.DimEmployeeId
  GROUP BY a.PersonPK, d.MonthKey
)
SELECT
  a.Division,
  s.MonthKey,
  SUM(Completed)*1.0/NULLIF(SUM(Total),0) AS ComplianceRate
FROM scored s
JOIN audience a ON a.PersonPK = s.PersonPK
GROUP BY a.Division, s.MonthKey;
4.3 Content sustainment review
sql

SELECT a.Activity_PK, a.Code, a.Name, a.Active,
       DATEDIFF(year, a.LastUpdateDate, GETDATE()) AS YearsSinceUpdate,
       e.FullName AS OwnerName
FROM dbo.TBL_TMX_ACTIVITY a
LEFT JOIN Analytics.DimEmployee e ON e.SourceID = a.OwnerEmployeeSourceId
WHERE a.Active = 1 AND DATEDIFF(year, a.LastUpdateDate, GETDATE()) > 2;
5) Validation and Interpretation Notes
Always check audience count vs. HR roster for the same date range.

Drill to employee-month level when totals look off—this grain reveals denominator issues.

Null month = 100% compliance by convention (no required courses due).

“0% compliance” means overdue items exist; confirm via RequirementStatus = 3.

Ownerless activities often correlate with compliance holes—cross-reference audit outputs.

6) References to Other Guides
Topic	Reference
Audience and org structure	user_lifecycle_and_org_structure.md
Attempt/completion and compliance patterns	learning_activity_and_performance_patterns.md
Ratio math, month keys, and performance	query_design_best_practices.md
Content ownership and sustainment	content_integrity_and_link_audit_patterns.md
Data model reference	sumtotal_data_model_reference.md

End of file — query_reasoning_framework.md

---

# Appendix A — Legacy Reasoning Framework Details (from prior guide)

Here’s **File 2 of 6 — `query_reasoning_framework.md`**.
This file defines *how the LLM (or a contributor)* should reason through the process of turning a business question into a valid SumTotal query or API plan.

---

# `query_reasoning_framework.md`

## Purpose

Establish a consistent framework for reasoning about SumTotal queries.
Every contributor and LLM instance should follow these steps when interpreting a business question, identifying relevant data sources, and outlining query logic—without needing to memorize SQL syntax.

---

## 1. Core Reasoning Pipeline

### Step 1: Understand Intent

Identify **what the question is asking** in plain language.
Examples:

* “How many new starters completed required training?” → counts completions filtered by start date.
* “Which activities haven’t been used since May?” → activity engagement over time.

### Step 2: Identify Data Entities

Decide which **SumTotal entities** are needed:

| Question Type | Core Entities                                       |
| ------------- | --------------------------------------------------- |
| User-based    | `Person`, `PersonOptional1`, `PersonDomain`         |
| Course-based  | `TBL_TMX_ACTIVITY`, `Analytics.DimActivity`         |
| Performance   | `FactActivityAttempt`, `Transcript`, `Registration` |

### Step 3: Choose Data Layer

Select the optimal layer for accuracy and freshness:

| Layer             | When to Use                                  |
| ----------------- | -------------------------------------------- |
| **Analytics**     | Trend reporting, aggregates, lag acceptable  |
| **OData**         | Live completion checks, ad-hoc verifications |
| **Transactional** | Domain, HR, and user lifecycle logic         |
| **REST API**      | Real actions (assign/register/complete)      |

### Step 4: Define Filters

* **Time filters:** Start/end date, quarter, rolling period
* **Org filters:** Department (`Text5`), Domain, Manager
* **Status filters:** Active users, completion status, course active flag

### Step 5: Determine Metrics and Grain

* Count distinct users or activities
* Aggregate by week, month, quarter
* Calculate deltas (e.g., days between start and first attempt)

### Step 6: Map Entities to Relationships

Link relevant tables:

```
Person → FactActivityAttempt → DimActivity
Person → Transcript (OData)
Person → Domain / Organization
```

### Step 7: Formulate Conceptual Query

Produce a logical outline:

```
1. Select main population (Person)
2. Join to attempt or transcript data
3. Filter by time or activity domain
4. Aggregate (COUNT DISTINCT user)
5. Output metrics per activity or department
```

---

## 2. Reasoning Dimensions

| Dimension                | Considerations                                                   |
| ------------------------ | ---------------------------------------------------------------- |
| **User State**           | Include `Active = 1` or `StatusCode IN (1,5)` for on-leave users |
| **Completion**           | Use `CompletionStatus = 'Completed'` or equivalent numeric flag  |
| **Date Source**          | Prefer `EndDate` for completions, fallback to `StartDate`        |
| **Week vs. Month Logic** | Use ISO weeks for consistency; document rollover points          |
| **Multiple Attempts**    | Aggregate using `MAX(EndDate)` or latest transcript record       |

---

## 3. Parameterization Pattern

| Parameter           | Type        | Description                       |
| ------------------- | ----------- | --------------------------------- |
| `@StartDate`        | Date        | Lower bound for date filters      |
| `@EndDate`          | Date        | Upper bound                       |
| `@ActivityCodeList` | Table/Array | Filter to curated codes           |
| `@Department`       | Text        | Optional filter on `Text5`        |
| `@SinceDate`        | Date        | Used for “last taken since” logic |

---

## 4. Typical Business Question Patterns

| Question                                                         | Reasoning Summary                                                                               |
| ---------------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| “Show completions by department for 2025”                        | Join attempts → user → department; filter `CompletionStatus='Completed'` and `EndDate` in 2025. |
| “Which activities have zero attempts this quarter?”              | Join activities → attempts; identify codes not present in attempt data.                         |
| “Who hasn’t completed their compliance module since June?”       | Subquery for completions after June; compare against eligible user list.                        |
| “How many days did it take after start date for first training?” | Join users → attempts; `DATEDIFF(day, StartDate, MIN(AttemptDate))`.                            |

---

## 5. Output Design Pattern

Structure every output with clear grain and labels:

* Grain = user, activity, or department
* Each column = one metric (e.g., `AttemptCount`, `CompletedCount`, `LastTakenDate`)
* Always include identifiers (`PersonNumber`, `ActivityCode`, `Department`) for traceability.

Avoid mixing time grains (weekly + monthly) in one dataset unless explicitly requested.

---

## 6. Validation and Sanity Checks

Before finalizing a query:

* Verify population size vs. expected headcount.
* Check `NULL` handling for start and end dates.
* Compare Analytics vs. OData counts when accuracy matters.
* Confirm filters don’t exclude leavers or inactive users unintentionally.

---

## 7. Notes for Contributors

* When adding new question templates, place them under **Section 4** in the same “Question → Reasoning Summary” table.
* Avoid using vendor-specific SQL; reasoning should stay schema-agnostic.
* If a new metric (e.g., *average score per domain*) appears, document the reasoning first—code later.
* Keep outlines brief (1–3 steps per concept).

---

## Related Guides

* [sumtotal_data_model_reference.md](./sumtotal_data_model_reference.md)
* [user_lifecycle_and_org_structure.md](./user_lifecycle_and_org_structure.md)
* [learning_activity_and_performance_patterns.md](./learning_activity_and_performance_patterns.md)
* [content_integrity_and_link_audit_patterns.md](./content_integrity_and_link_audit_patterns.md)
* [query_design_best_practices.md](./query_design_best_practices.md)

---

**End of File 2 — `query_reasoning_framework.md`**
