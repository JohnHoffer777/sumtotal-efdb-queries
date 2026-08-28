# learning_activity_and_performance_patterns.md

> How we interpret learning activities, attempts, completions, and compliance scoring across SumTotal’s data layers.

---

## Purpose

This guide standardizes patterns for analyzing learning activity data—everything from attempts and completions to compliance metrics.  
It defines **fact-level joins**, **roll-up logic**, and **time-based views** for analytics and OData/REST contexts.

Use this alongside:
- `sumtotal_data_model_reference.md` for keys and joins  
- `user_lifecycle_and_org_structure.md` for audience logic  
- `query_reasoning_framework.md` for business question templates

---

## Contents
1. Core concepts and joins  
2. Attempts and completions  
3. Activity-level performance metrics  
4. Curriculum and multi-activity patterns  
5. Trend and “time-to-complete” analyses  
6. Compliance scoring from due exceptions (NEW)  
7. Validation and debugging checklist

---

## 1) Core Concepts and Joins

| Concept | Data Source | Key Relationships | Notes |
| -------- | ------------ | ---------------- | ----- |
| **Activity metadata** | `TBL_TMX_ACTIVITY` / `DimActivity` | `Activity_PK` ↔ `DimActivity.SourceID` | Use `ActivityCode`, `Name`, `Active` for filters. |
| **Attempts** | `FactActivityAttempt` | `DimActivityId` ↔ `DimActivity.DimActivityId` | Raw attempt and completion details. |
| **Completions (live)** | OData `Transcript` | `PersonId`, `ActivityId` | Shows current completion status per learner. |
| **Assignments / Registration / Attempt** | REST API sequence | N/A | Assignment → Registration → Attempt → Transcript. |
| **Audience (scope)** | From lifecycle guide | `PersonPK`, `Division`, `Department` | Define before scoring. |

---

## 2) Attempts and Completions

### 2.1 Transactional attempt summary
```sql
SELECT
  fa.DimActivityId,
  da.ActivityCode,
  da.ActivityName,
  COUNT(DISTINCT fa.EmpFK) AS LearnerCount,
  SUM(CASE WHEN fa.CompletionStatus = 'Completed' THEN 1 ELSE 0 END) AS CompletedCount,
  CAST(SUM(CASE WHEN fa.CompletionStatus = 'Completed' THEN 1 ELSE 0 END) AS decimal(9,4))
   / NULLIF(COUNT(DISTINCT fa.EmpFK), 0) AS CompletionRate
FROM Analytics.FactActivityAttempt fa
JOIN Analytics.DimActivity da ON da.DimActivityId = fa.DimActivityId
GROUP BY fa.DimActivityId, da.ActivityCode, da.ActivityName;
2.2 OData live completion check
sql

-- Filters live transcript for a specific activity
GET /odata/api/Transcript?$filter=ActivityId eq {activityId} and CompletionStatus eq 'Completed'
2.3 REST completion verification
bash

GET /apis/api/v1/users/{userId}/activities/{activityId}/progress/details
3) Activity-Level Performance Metrics
Metric	Definition	Notes
Completion Rate	Completed ÷ Attempted	Primary metric for learning activity performance.
Unique Learners	Count of distinct PersonPK or EmpFK	Always use person-level distinct count.
Attempts per Learner	Total attempts ÷ distinct learners	Useful for re-takes analysis.
Average Score	AVG(Score) filtered to completed attempts	Check status filters carefully.

4) Curriculum and Multi-Activity Patterns
4.1 Curriculum completions
sql

WITH course_attempts AS (
  SELECT EmpFK, DimActivityId, CompletionStatus
  FROM Analytics.FactActivityAttempt
  WHERE DimActivityId IN (SELECT DimActivityId FROM Analytics.DimActivity WHERE ActivityPrimaryDomain = 'CURRICULUM')
)
SELECT
  EmpFK,
  SUM(CASE WHEN CompletionStatus = 'Completed' THEN 1 ELSE 0 END) AS CompletedCourses,
  COUNT(*) AS AssignedCourses,
  CAST(SUM(CASE WHEN CompletionStatus = 'Completed' THEN 1 ELSE 0 END) AS decimal(9,4))
   / NULLIF(COUNT(*), 0) AS CurriculumCompletionRate
FROM course_attempts
GROUP BY EmpFK;
4.2 Registration patterns (WBT vs. ILT)
WBT: registration occurs automatically at launch; single attempt record expected.

ILT: requires roster addition (PUT /apis/api/v1/roster/{activityId}/users) before marking complete.

5) Trend and “Time-to-Complete” Analyses
5.1 Completion trends
sql

SELECT
  CONVERT(char(7), fa.EndDate, 126) AS MonthKey,  -- yyyy-MM
  COUNT(DISTINCT fa.EmpFK) AS CompletedLearners
FROM Analytics.FactActivityAttempt fa
WHERE fa.CompletionStatus = 'Completed'
GROUP BY CONVERT(char(7), fa.EndDate, 126)
ORDER BY MonthKey;
5.2 Time to first completion (for new hires)
sql

SELECT
  p.PersonNumber,
  DATEDIFF(day, p.StartDate, MIN(fa.EndDate)) AS DaysToFirstTraining
FROM dbo.Person p
JOIN Analytics.FactActivityAttempt fa
  ON fa.EmpFK = p.PersonPK
WHERE fa.CompletionStatus = 'Completed'
GROUP BY p.PersonNumber, p.StartDate;
6) Compliance Scoring from Due Exceptions ✅ (New)
This pattern consolidates prior division and manager-level compliance queries into a single, reusable model.

6.1 Data sources
Table/View	Purpose	Key Fields
Analytics.FactActivityDueException	Stores due, completed, and overdue assignments	DimEmployeeId, DimActivityId, DueDate, EndDate, DimRequirementStatusId
Analytics.DimActivity	Course metadata	SourceID, ActivityCode, ActivityName, Active
Person / PersonOptional1	Employee + org info	PersonPK, Text3=Division, Text5=Department
Audience CTE	Scope of in-scope users (see lifecycle guide)	PersonPK, Division, Department

6.2 Requirement status mapping
RequirementStatusID	Meaning	Include?
0	Not Due / Exempt	No
1	Open / Pending	Yes
2	Completed	Yes
3	Overdue	Yes (flagged)

6.3 Canonical compliance pattern
sql

DECLARE @StartDate date = DATEFROMPARTS(2025, 1, 1);
DECLARE @EndDateEx date = DATEFROMPARTS(2025, 11, 1); -- exclusive upper bound

WITH audience AS (
  SELECT PersonPK, PersonNumber, o.Text3 AS Division, o.Text5 AS Department
  FROM dbo.Person p
  JOIN dbo.PersonOptional1 o ON o.PersonPK = p.PersonPK
  WHERE p.Active = 1
),
due AS (
  SELECT
    f.DimEmployeeId,
    f.DimActivityId,
    f.DueDate,
    f.EndDate,
    f.DimRequirementStatusId,
    CASE
      WHEN f.DimRequirementStatusId = 2 THEN 'Completed'
      WHEN f.DimRequirementStatusId = 3 THEN 'Overdue'
      ELSE 'Open'
    END AS StatusLabel,
    CONVERT(char(7), f.DueDate, 126) AS MonthKey
  FROM Analytics.FactActivityDueException f
  WHERE f.DueDate >= @StartDate
    AND f.DueDate < @EndDateEx
),
scored AS (
  SELECT
    a.PersonPK,
    a.PersonNumber,
    a.Division,
    a.Department,
    d.MonthKey,
    SUM(CASE WHEN d.StatusLabel = 'Completed' THEN 1 ELSE 0 END) AS CompletedCount,
    SUM(CASE WHEN d.StatusLabel IN ('Completed','Overdue') THEN 1 ELSE 0 END) AS TotalDueCount,
    SUM(CASE WHEN d.StatusLabel = 'Overdue' THEN 1 ELSE 0 END) AS OverdueCount
  FROM due d
  JOIN audience a ON a.PersonPK = d.DimEmployeeId
  GROUP BY a.PersonPK, a.PersonNumber, a.Division, a.Department, d.MonthKey
),
monthly AS (
  SELECT
    Division,
    MonthKey,
    SUM(CompletedCount) AS Completed,
    SUM(TotalDueCount) AS Total,
    CAST(SUM(CompletedCount) AS decimal(9,4)) / NULLIF(SUM(TotalDueCount), 0) AS ComplianceRate
  FROM scored
  GROUP BY Division, MonthKey
),
overall AS (
  SELECT
    Division,
    CAST(SUM(CASE WHEN OverdueCount = 0 THEN 1 ELSE 0 END) AS decimal(9,4))
     / NULLIF(COUNT(*), 0) AS OverallComplianceRate
  FROM scored
  GROUP BY Division
)
SELECT m.Division, m.MonthKey, m.ComplianceRate, o.OverallComplianceRate
FROM monthly m
JOIN overall o ON o.Division = m.Division
ORDER BY m.Division, m.MonthKey;
6.4 Key practices
Employee-month grain: group at PersonPK × MonthKey, not activity × person.

Audience filter: always INNER JOIN audience first to ensure denominator correctness.

Null month fill: when pivoting, default missing months to 1.0000 (100% compliance).

Overall score: compute once per employee (over entire window), then aggregate to division.

Performance: index on DueDate and DimRequirementStatusId.

6.5 Validation checklist
 Sample employees—verify status transitions (Open → Completed → Overdue).

 Monthly sums match HR compliance dashboards.

 Spot-check “Overdue” counts align with expected due windows.

 Ensure no duplicate MonthKey per PersonPK.

7) Validation and Debugging Checklist
Check	Why
Verify row counts vs. expected learners	ensures audience/fact join correctness
Cross-check OData transcript vs. warehouse	confirms ETL delay assumptions
Watch for inactive activities	filter DimActivity.Active = 1
Consistent date types (date vs datetime)	avoids rounding mismatches
Aggregation level	confirm grouping keys (person, month, division)

End of file — learning_activity_and_performance_patterns.md

---

# Appendix A — Legacy Activity and Performance Patterns (from prior guide)

Here’s **File 4 of 6 — `learning_activity_and_performance_patterns.md`**.
This guide provides the reasoning foundation for any **activity-, attempt-, or completion-based** analysis — the heart of most SumTotal reporting work.

---

# `learning_activity_and_performance_patterns.md`

## Purpose

Define reasoning structures for analyzing **learning activity engagement**, **attempts**, and **completions** across SumTotal data sources.
Covers how to think about metrics like “attempts by month,” “last taken,” “completion rate,” and “inactive courses.”

---

## 1. Core Entities

| Table / Entity                    | Role                          | Key Fields                                                                    |
| --------------------------------- | ----------------------------- | ----------------------------------------------------------------------------- |
| **TBL_TMX_ACTIVITY**              | Transactional course master   | `Activity_PK`, `Code`, `Name`, `Active`, `launchURL`                          |
| **Analytics.DimActivity**         | Reporting activity dimension  | `DimActivityId`, `SourceID`, `ActivityCode`, `ActivityName`, `Active`         |
| **Analytics.FactActivityAttempt** | Attempt fact table            | `DimActivityId`, `StartDate`, `EndDate`, `CompletionStatus`, `Score`, `EmpFK` |
| **Transcript (OData)**            | Completion record (live data) | `PersonId`, `ActivityId`, `CompletionStatus`, `CompletionDate`, `Score`       |
| **Registration (OData)**          | Enrollment/active attempt     | `PersonId`, `ActivityId`, `RegStatus`, `RegDate`                              |

---

## 2. Core Reasoning Flows

| Business Question                                             | Reasoning Summary                                                                                           |
| ------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| **“How many users attempted each course this month?”**        | Join `FactActivityAttempt` → `DimActivity`; count distinct `EmpFK` per activity where `StartDate` in month. |
| **“Which courses have had no attempts in the last 90 days?”** | Identify all active courses in `DimActivity`; filter out those with recent attempts.                        |
| **“Show last completion date per course.”**                   | `MAX(EndDate)` or `MAX(CompletionDate)` grouped by activity.                                                |
| **“What percentage of attempts resulted in completion?”**     | `COUNT WHERE Completed` ÷ total attempts per activity.                                                      |
| **“Which activities are new and have rising participation?”** | Month-over-month growth of distinct user attempts.                                                          |

---

## 3. Time-Based Aggregation

Common approaches:

* **Monthly:** `FORMAT(StartDate, 'yyyy-MM')` or numeric month key.
* **Weekly:** `DATEPART(ISO_WEEK, StartDate)` with `YEAR(StartDate)` for context.
* **Rolling Periods:** filter `StartDate >= DATEADD(day, -90, GETDATE())`.
* **Custom Year Windows:** e.g., June→May cycles for compliance reporting.

> **Performance Tip:** Avoid `FORMAT()` on large datasets; precompute month keys for joins or pivots.

---

## 4. Completion & Attempt Logic

| Condition                                 | Interpretation                           |
| ----------------------------------------- | ---------------------------------------- |
| `CompletionStatus = 'Completed'` or `= 1` | Successful completion                    |
| `EndDate IS NOT NULL`                     | Attempt finished (even if incomplete)    |
| `StartDate IS NULL`                       | Assigned but never started               |
| `Score IS NULL` and completed             | Auto-completed or pass/fail logic        |
| `Score < 80` and completed                | Potential compliance gap (custom metric) |

**Derived Metrics Examples:**

* `LastAttemptDate = MAX(COALESCE(EndDate, StartDate))`
* `AttemptsSinceDate = COUNT WHERE StartDate >= @SinceDate`
* `CompletionsSinceDate = COUNT WHERE CompletionStatus='Completed' AND EndDate >= @SinceDate`

---

## 5. Data Sources by Use Case

| Use Case                       | Best Source                        | Rationale                     |
| ------------------------------ | ---------------------------------- | ----------------------------- |
| **Historical trend reporting** | `Analytics` schema                 | Optimized for aggregation     |
| **Real-time completion check** | `OData Transcript`                 | Reflects up-to-date status    |
| **User-level behavior**        | `FactActivityAttempt`              | Includes in-progress attempts |
| **Course metadata lookup**     | `TBL_TMX_ACTIVITY` / `DimActivity` | Contains Code and launch info |

---

## 6. Aggregation Patterns

**Monthly Heatmap Logic**

1. Join `FactActivityAttempt` → `DimActivity`.
2. Filter by `StartDate` range (e.g., `2024-06-01` to `2025-05-31`).
3. Group by `ActivityCode` and calendar month.
4. Count distinct `EmpFK`.

**Rolling 12-Month Trend**

1. Filter `StartDate >= DATEADD(month, -12, GETDATE())`.
2. Summarize by month and domain or department.

**Completion Rate by Department**

1. Join attempts to `PersonOptional1` (`Text5 = Department`).
2. Calculate total vs. completed counts per department.

---

## 7. Advanced Use Cases

| Scenario                             | Reasoning Pattern                                                                       |
| ------------------------------------ | --------------------------------------------------------------------------------------- |
| **Last Taken & Since Date Analysis** | For compliance tracking, select `MAX(EndDate)` and `COUNT WHERE EndDate >= @SinceDate`. |
| **Active vs. Inactive Activities**   | Compare `Active` flag in `DimActivity` to attempt presence.                             |
| **Cross-domain Performance**         | Join `PersonDomain` → `Organization` to group completions by domain.                    |
| **New Activity Uptake**              | Find activities created in past 3 months with ≥10 unique users.                         |

---

## 8. Validation and QA

* Always verify that inactive activities are excluded when counting engagement.
* Cross-check total attempts vs. Transcript completions for discrepancies.
* Use `DISTINCT EmpFK` to avoid counting multiple attempts by same user.
* Ensure consistent time zone handling when comparing API timestamps vs. DB data.

---

## 9. Notes for Contributors

* When you introduce new performance metrics (e.g., average time-to-complete), define the **calculation logic** here before adding SQL examples elsewhere.
* Keep completion criteria unified (`CompletionStatus = 1` or `'Completed'`).
* Avoid referencing tenant-specific fields unless clearly labeled.
* For cross-year matrices (June–May), document period boundaries to ensure LLM can reproduce logic correctly.

---

## Related Guides

* [sumtotal_data_model_reference.md](./sumtotal_data_model_reference.md)
* [query_reasoning_framework.md](./query_reasoning_framework.md)
* [user_lifecycle_and_org_structure.md](./user_lifecycle_and_org_structure.md)
* [content_integrity_and_link_audit_patterns.md](./content_integrity_and_link_audit_patterns.md)
* [query_design_best_practices.md](./query_design_best_practices.md)

---

**End of File 4 — `learning_activity_and_performance_patterns.md`**

---
