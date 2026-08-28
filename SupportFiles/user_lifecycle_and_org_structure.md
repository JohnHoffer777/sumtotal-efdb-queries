# user_lifecycle_and_org_structure.md

> How we define “who counts” — employment state, dates, org structure, and audiences — for any reporting or compliance question.

---

## Purpose

Provide **canonical audience-building patterns** so every query has a defensible, consistent denominator before scoring attempts, completions, or compliance. This file standardizes:
- Employment/eligibility logic (active vs. terminated, start/end effects)
- Org structure (Division/Department, manager hierarchy)
- Date-effective audiences (as-of, month-based)
- Reusable SQL templates/CTEs and validation checks

Use this first, then layer outcome logic (attempts/compliance) from the other guides.

---

## Contents
1. Principles
2. Employment & Date Semantics
3. Org Structure Sources & Keys
4. Audience Templates (copy/paste CTEs)
5. Manager/Hierarchy Filters
6. Month-Based Audiences (for compliance)
7. Validation Checklist
8. Edge Cases & FAQs

---

## 1) Principles

- **Audience first, then score.** Define *who is in scope* before joining to attempts/compliance facts.
- **One grain, one window.** Keep the audience at **person grain** for an **as-of date** or a **month**; don’t mix.
- **Deterministic org joins.** Choose one org path (Division/Department) and one manager lens per query.
- **Stable external IDs.** Prefer `PersonNumber` as the business key (join to PKs as needed).
- **Don’t average ratios.** Roll up employee-level results, then compute rates once (see compliance guide).

---

## 2) Employment & Date Semantics

### Active employment (as-of)
A person is “active” on `@AsOfDate` when:
- `Person.Active = 1` **and**
- `Person.StartDate <= @AsOfDate` **and**
- (`Person.EndDate IS NULL OR Person.EndDate > @AsOfDate`)

> Use `>` for end date so the last day employed still counts.

### Active employment (monthly windows)
For a month window `[MonthStart, NextMonthStart)`:
- `Person.StartDate < NextMonthStart` **AND**
- (`Person.EndDate IS NULL OR Person.EndDate >= MonthStart`)
- Optional: require **actively employed at any point** in the month vs. *entire* month (choose per KPI).

---

## 3) Org Structure Sources & Keys

- **Division / Department** typically live in **extended person** attributes (e.g., `PersonOptional1`):
  - `PersonOptional1.PersonFK → Person.PersonPK`
  - Common fields: `Text3 = Division`, `Text5 = Department` (confirm per tenant)
- **Manager** fields can be direct (e.g., `ManagerName5` or `ManagerPersonPK`) or via a dedicated hierarchy table.
- **Primary join keys**
  - To facts (analytics): `Person.PersonPK → Fact.EmpFK`
  - To REST/OData: `Person.PersonNumber` (external id)

> Decide your canonical Division/Department mapping once per tenant and reuse.

---

## 4) Audience Templates (copy/paste CTEs)

### 4.1 As-Of Audience (Division + Active)
```sql
DECLARE @AsOfDate date = GETDATE();
DECLARE @Division nvarchar(200) = N'ACME - US';

WITH base_people AS (
  SELECT p.PersonPK, p.PersonNumber, p.FullName, p.Active, p.StartDate, p.EndDate
  FROM dbo.Person p
  WHERE p.Active = 1
    AND p.StartDate <= @AsOfDate
    AND (p.EndDate IS NULL OR p.EndDate > @AsOfDate)
),
org AS (
  SELECT po.PersonFK AS PersonPK, po.Text3 AS Division, po.Text5 AS Department
  FROM dbo.PersonOptional1 po
),
audience AS (
  SELECT b.*
  FROM base_people b
  JOIN org o ON o.PersonPK = b.PersonPK
  WHERE (@Division IS NULL OR o.Division = @Division)
)
SELECT * FROM audience;

4.2 As-Of Audience (Department list)
DECLARE @AsOfDate date = GETDATE();

WITH active_people AS (
  SELECT p.PersonPK, p.PersonNumber
  FROM dbo.Person p
  WHERE p.Active = 1
    AND p.StartDate <= @AsOfDate
    AND (p.EndDate IS NULL OR p.EndDate > @AsOfDate)
),
org AS (
  SELECT po.PersonFK AS PersonPK, po.Text5 AS Department
  FROM dbo.PersonOptional1 po
),
audience AS (
  SELECT ap.PersonPK, ap.PersonNumber, o.Department
  FROM active_people ap
  JOIN org o ON o.PersonPK = ap.PersonPK
  WHERE o.Department IN (N'Operations', N'Engineering', N'Sales')
)
SELECT * FROM audience;

4.3 “Audience 24.1” Pattern (compose-first, inner-join later)

Build audience as a standalone CTE then join it inner to any scoring query.

-- Step 1: audience
WITH audience AS (
  SELECT p.PersonPK, p.PersonNumber, o.Text3 AS Division, o.Text5 AS Department
  FROM dbo.Person p
  JOIN dbo.PersonOptional1 o ON o.PersonPK = p.PersonPK
  WHERE p.Active = 1
    AND p.StartDate <= @AsOfDate
    AND (p.EndDate IS NULL OR p.EndDate > @AsOfDate)
    -- optional manager filters (see Section 5)
    -- optional domain filters
)
-- Step 2: use audience in downstream query
SELECT a.PersonNumber, a.Division, a.Department, -- ...
FROM audience a
JOIN /* your fact(s) */ f ON f.EmpFK = a.PersonPK
-- ... rest of scoring logic here
;

5) Manager / Hierarchy Filters
5.1 Direct manager field

If the tenant exposes ManagerName5 or ManagerPersonPK on Person:

WHERE (p.ManagerName5 = N'Jane Manager' OR @ManagerName IS NULL)

5.2 Hierarchy table (recursive CTE)

If you have a table like OrgHierarchy(ManagerPK, DirectReportPK), build a roll-down:

DECLARE @ManagerPersonPK int = 12345;

WITH chain AS (
  SELECT oh.DirectReportPK
  FROM dbo.OrgHierarchy oh
  WHERE oh.ManagerPK = @ManagerPersonPK
  UNION ALL
  SELECT oh2.DirectReportPK
  FROM dbo.OrgHierarchy oh2
  JOIN chain c ON c.DirectReportPK = oh2.ManagerPK
)
SELECT DISTINCT dr.PersonPK
FROM chain c
JOIN dbo.Person dr ON dr.PersonPK = c.DirectReportPK;


Then inner-join this set to audience.

6) Month-Based Audiences (for compliance)

Use month keys and an employee-month audience to align with due/compliance facts.

DECLARE @MonthStart date = DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1);
DECLARE @NextMonthStart date = DATEADD(MONTH, 1, @MonthStart);

WITH month_people AS (
  SELECT p.PersonPK, p.PersonNumber
  FROM dbo.Person p
  WHERE p.StartDate < @NextMonthStart
    AND (p.EndDate IS NULL OR p.EndDate >= @MonthStart)
    AND p.Active = 1
),
org AS (
  SELECT po.PersonFK AS PersonPK, po.Text3 AS Division, po.Text5 AS Department
  FROM dbo.PersonOptional1 po
),
audience_month AS (
  SELECT mp.PersonPK, mp.PersonNumber, o.Division, o.Department,
         CONVERT(char(7), @MonthStart, 126) AS MonthKey -- yyyy-MM
  FROM month_people mp
  JOIN org o ON o.PersonPK = mp.PersonPK
)
SELECT * FROM audience_month;


For multi-month windows, generate a calendar table of month starts and cross-join to eligible people, then filter per month. Always keep the employee × month grain.

7) Validation Checklist

Before scoring outcomes, verify:

 Row count sanity: audience total vs. HR headcount for the same scope/date.

 Null orgs: any Division/Department missing? Decide whether to exclude or tag as '(Unspecified)'.

 Manager filter correctness: does the set match the expected team roster?

 Date logic: spot-check people near start/end dates.

 No dupes: ensure one row per PersonPK (as-of) or per PersonPK × MonthKey (monthly).

 Join cardinalities: inner joins to audience; left joins from facts only when intentionally broadening.

8) Edge Cases & FAQs

Q: Leaves of absence?
If LOA is modeled (flag or status), decide whether LOA counts as in-scope. Usually excluded for compliance denominator; document your choice.

Q: Transfers mid-month?
Pick a single rule: snapshot at month start or last org of the month. The snapshot rule is simpler and consistent for trend lines.

Q: Terminated on first day of month?
Our monthly template includes anyone with EndDate >= MonthStart. If policy differs, switch to > MonthStart.

Q: Missing Division/Department?
Backfill from HR master if available, or tag as '(Unspecified)' and exclude from divisional rollups while counting in overall.

Q: Multiple manager fields?
Prefer the canonical hierarchy source (table or authoritative field). Avoid mixing sources in one query.

Copy/Paste Starter: Universal Audience CTE
/* Parameters */
DECLARE @AsOfDate date = GETDATE();
DECLARE @Division nvarchar(200) = NULL;   -- set or leave NULL
DECLARE @Department nvarchar(200) = NULL; -- set or leave NULL

/* Canonical audience */
WITH audience AS (
  SELECT
    p.PersonPK,
    p.PersonNumber,
    p.FullName,
    o.Text3 AS Division,
    o.Text5 AS Department
  FROM dbo.Person p
  JOIN dbo.PersonOptional1 o ON o.PersonPK = p.PersonPK
  WHERE p.Active = 1
    AND p.StartDate <= @AsOfDate
    AND (p.EndDate IS NULL OR p.EndDate > @AsOfDate)
    AND (@Division   IS NULL OR o.Text3 = @Division)
    AND (@Department IS NULL OR o.Text5 = @Department)
)
SELECT * FROM audience;


Reuse this CTE in any downstream query: ... FROM audience a JOIN Fact ... ON Fact.EmpFK = a.PersonPK

End of file — user_lifecycle_and_org_structure.md

---

# Appendix A — Additional Lifecycle and Org-Structure Patterns (from prior guide)

Here’s **File 3 of 6 — `user_lifecycle_and_org_structure.md`**.
This guide captures reasoning around **people, employment lifecycle, domains, and organizational context**.
It defines how to build questions about users, tenure, leavers, and departmental rollups.

---

# `user_lifecycle_and_org_structure.md`

## Purpose

Provide reasoning patterns for **user-based analysis** in SumTotal — including employment start/end logic, department-level rollups, and identifying active or eligible users.
All starter/leaver and org-structure questions derive from this file.

---

## 1. Core Entities

| Table / Entity                       | Role                               | Key Fields                                                                                |
| ------------------------------------ | ---------------------------------- | ----------------------------------------------------------------------------------------- |
| **Person**                           | Primary user record                | `PersonPK`, `PersonNumber`, `StartDate`, `EndDate`, `Active`, `StatusCode`, `CreatedDate` |
| **PersonOptional1**                  | Extended user info                 | `Text5` (Department), `Text1–Text4` (custom fields)                                       |
| **PersonDomain**                     | Maps users to learning domains     | `PersonFK`, `DomainFK`                                                                    |
| **USERLOGIN / USERLOGINHISTORY / CFR_USERLOGIN** | Current login state / login events / audited login-account mutations | `PersonFK`, `UserEnabled`, `LoginDate`, `LOGACTIONTM` |
| **Organization**                     | Domain or business unit definition | `OrganizationPK`, `Name`                                                                  |

---

## 2. Lifecycle Logic Patterns

| Business Question                                                       | Reasoning Pattern                                                                                     |
| ----------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| **“Who are the new starters this period?”**                             | Users with `StartDate` between `@StartDate` and `@EndDate`, `Active = 1`.                             |
| **“Who are the leavers this period?”**                                  | Users where `EndDate` between the same date range or `Active = 0`.                                    |
| **“How many users were eligible during Q1?”**                           | Include users with `StartDate` before `@EndDate` and (`EndDate` IS NULL or `EndDate` ≥ `@StartDate`). |
| **“How long after starting did a user complete their first activity?”** | `DATEDIFF(day, StartDate, MIN(AttemptDate))` using join to attempts.                                  |
| **“Who hasn’t logged in for 90+ days?”**                                | `MAX(LoginDate)` < (GETDATE() - 90) and `Active = 1`.                                                 |

---

## 3. Eligibility and Employment Logic

When computing eligible populations:

* Exclude **external accounts** (`PersonNumber LIKE 'EXT-%'`).
* Include **on-leave** users (`StatusCode = 5` or `6`).
* Include users whose `CreatedDate` ≤ reporting end date, even if `StartDate` is NULL.
* Treat `NULL EndDate` as currently active.

**Eligibility formula:**

```
Eligible if:
(StartDate ≤ @EndDate OR CreatedDate ≤ @EndDate)
AND (EndDate IS NULL OR EndDate ≥ @StartDate)
```

---

## 4. Organizational Reasoning

| Topic                       | Pattern                                                  |
| --------------------------- | -------------------------------------------------------- |
| **Department Filtering**    | Join `PersonOptional1` on `PersonPK`; filter by `Text5`. |
| **Domain Membership**       | Join `PersonDomain` to `Organization` for `DomainFK`.    |
| **Hierarchy Reporting**     | Roll up counts by `Organization.Name` or `Text5`.        |
| **Manager or Role Filters** | Use extended fields or HR imports when available.        |

**Typical Grouping:**

* Department → `PersonOptional1.Text5`
* Domain → `Organization.Name`
* Country or Company → Custom attribute or `CompanyCd`

---

## 5. Time-Based Aggregation

Standard groupings:

| Time Unit   | Source Field                      | Use Case                      |
| ----------- | --------------------------------- | ----------------------------- |
| **Week**    | `DATEPART(ISO_WEEK, StartDate)`   | Starters/leavers by week      |
| **Month**   | `FORMAT(StartDate, 'yyyy-MM')`    | Monthly joins                 |
| **Quarter** | Predefined ranges or lookup table | Quarterly eligibility metrics |

When crossing year boundaries, always use `ISO_WEEK` for week numbers to prevent “Week 53” duplication.

---

## 6. User Movement Analysis

Common metric flows:

```
Person → Employment Dates → Attempt or Login → Aggregation
```

Example reasoning patterns:

* New Starters vs. Leavers comparison: count both within same period.
* Active users by domain: filter `Active = 1` and join to `PersonDomain`.
* First Attempt Delay: join to `FactActivityAttempt` and find earliest attempt date.

---

## 7. Edge Case Notes

* **Rehires:** Users with multiple employment periods; identify by reused `PersonNumber` and new `StartDate`.
* **Inactive but registered:** May still appear in analytics facts; exclude using current `Active` flag.
* **Email gaps:** Some users lack `Email1`—use `SearchKey` or external HR table for email mapping.
* **Multi-domain users:** May require `DISTINCT` to prevent duplication in domain reports.

---

## 8. Notes for Contributors

* Keep eligibility formulas centralized here — avoid redefining them elsewhere.
* If your team creates a new **tenure-based metric** (e.g., average days employed before training), document it here as a reasoning pattern.
* When referencing external HR data sources, describe mappings conceptually, not by schema.
* Maintain consistent terminology: *eligible*, *active*, *starter*, *leaver*.

---

## Related Guides

* [sumtotal_data_model_reference.md](./sumtotal_data_model_reference.md)
* [query_reasoning_framework.md](./query_reasoning_framework.md)
* [learning_activity_and_performance_patterns.md](./learning_activity_and_performance_patterns.md)
* [query_design_best_practices.md](./query_design_best_practices.md)

---

**End of File 3 — `user_lifecycle_and_org_structure.md`**
