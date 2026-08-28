# query_design_best_practices.md

> Standard patterns and sanity checks to keep SumTotal queries accurate, performant, and maintainable.

---

## Purpose

Define shared conventions for writing, testing, and optimizing SQL used across our learning and compliance analytics.  
Applies to all transactional, analytics, and OData query designs.  
Every contributor should follow these practices before committing a new query or modification.

---

## Contents
1. Query composition philosophy  
2. Performance and validation  
3. Time-window handling  
4. Ratio math and compliance accuracy (NEW)  
5. Safe joins and key hygiene  
6. Output design and presentation  
7. Troubleshooting checklist

---

## 1) Query Composition Philosophy

| Principle | Description |
| ---------- | ------------ |
| **Audience first** | Always build the in-scope population (CTE `audience`) before joining to attempts or compliance facts. |
| **One source of truth** | Choose analytics marts when available; fall back to transactional tables only for attributes not present there. |
| **Readable first, optimize second** | Favor clarity—indent consistently, name all CTEs, and avoid cryptic abbreviations. |
| **Self-documenting CTEs** | Each logical block (`audience`, `attempts`, `completions`, `scored`) should be a discrete CTE. |
| **Re-use over duplication** | Parameterize divisions, dates, and filters—don’t hard-code values in multiple places. |

---

## 2) Performance and Validation

### Index/Join Efficiency
- Filter early in CTEs (`Active = 1`, `DueDate >= @StartDate`) before joins.
- Avoid `FORMAT()`—use `CONVERT(char(7), Date, 126)` for month keys.
- Use explicit date ranges (`BETWEEN` or `>= / <`) so the optimizer can leverage indexes.

### Validation Steps
- [ ] Row counts vs. expected population.
- [ ] Spot-check random employees for expected outcomes.
- [ ] Compare analytics vs. OData counts to gauge ETL latency.
- [ ] Confirm no duplicate `PersonPK × MonthKey` rows when monthly rollups are used.
- [ ] Confirm whether each source is current state or history. In this tenant, `CFR_` tables are audit history; use matching base tables for current-state counts.
- [ ] When attributing an import, distinguish a service account in `LOGACTIONBY` from the human submitter and require a direct request/submission record for confirmation.

---

## 3) Time-Window Handling

### 3.1 Inclusive/Exclusive Boundaries
Always define time windows with a **closed lower** and **open upper** bound:

```sql
WHERE f.DueDate >= @StartDate
  AND f.DueDate <  @EndDateEx
This avoids double-counting rows that land exactly on boundary days.

3.2 Month Keys
Generate MonthKey as:

sql

CONVERT(char(7), f.DueDate, 126)  -- yields 'YYYY-MM'
Do not use FORMAT(); it disables index usage and slows analytics marts.

3.3 Calendar Tables
For continuous month series (even those with zero results), create or reference a small calendar table (DimDate or inline list of month starts) and LEFT JOIN to fill missing months with 1.0000 compliance.

4) Ratio Math and Compliance Accuracy ✅ (New)
Derived from division/overall compliance rollups and prior employee-month queries.

4.1 Employee-level truth
Compute all ratios at the employee grain first.
Do not average ratios from smaller groups—this causes bias.

Bad:

sql

AVG(MonthlyComplianceRate)
Good:

sql

SUM(CompletedCount) * 1.0 / NULLIF(SUM(TotalDueCount),0)
4.2 Overall vs. Monthly
Monthly: Completed / Total per Division × Month.

Overall: one record per employee over the full window; mark “compliant” if no overdue.
Then aggregate:

sql

SUM(CASE WHEN OverdueCount = 0 THEN 1 ELSE 0 END) / COUNT(*)
4.3 Handling Null or Empty Months
When pivoting months, coalesce missing values to 1.0000 (100 % compliant) to reflect no due assignments rather than zero compliance.

4.4 Sample Validation Query
sql

SELECT Division, MonthKey,
       SUM(CompletedCount) AS Completed,
       SUM(TotalDueCount) AS Total,
       CAST(SUM(CompletedCount) AS decimal(9,4)) /
         NULLIF(SUM(TotalDueCount),0) AS ComplianceRate
FROM scored
GROUP BY Division, MonthKey;
5) Safe Joins and Key Hygiene
Risk	Symptom	Solution
Many-to-many joins (PersonOptional1, Activity)	inflated counts	deduplicate dimension first
Mixing analytics PKs with transactional PKs	missing rows	use bridging keys (DimActivity.SourceID ↔ Activity_PK)
Missing audience filter	over-counting denominator	always INNER JOIN audience before facts
Null divisions	rows in “(Unspecified)” bucket	COALESCE or filter per KPI
Reused aliases	ambiguous column refs	prefix all columns with alias

6) Output Design and Presentation
Consistent column names: Division, MonthKey, ComplianceRate, OverallComplianceRate.

Numeric formats: round only in presentation layers (ROUND(..., 4) if exporting).

Ordering: always ORDER BY Division, MonthKey for time series.

Comments: include source layer (-- Analytics.FactActivityDueException).

7) Troubleshooting Checklist
Question	Diagnostic Step
Compliance totals look low	Verify denominator includes only required/active activities.
Month pivot misaligned	Check MonthKey formatting and calendar join.
Some users missing	Ensure audience covers all divisions and correct date window.
Overdue counts inflated	Confirm RequirementStatusId mapping (2 = Completed, 3 = Overdue).
Perf slow on analytics mart	Ensure predicates on DueDate and status columns; drop unused columns.

End of file — query_design_best_practices.md

---

# Appendix A — Technical Query Design and Compliance Details (from prior guide)

Here’s **File 6 of 6 — `query_design_best_practices.md`**, the final core guide.
This file provides global standards for writing, maintaining, and reasoning about SumTotal SQL, OData, and REST queries — ensuring all contributors stay consistent.

---

# `query_design_best_practices.md`

## Purpose

Define universal best practices for **query design, parameterization, and optimization** across the SumTotal Query Intelligence project.
This file underpins every other guide — focusing on structure, naming, performance, and collaboration standards.

---

## 1. Naming and Conventions

| Element             | Standard                                                            | Example                                         |
| ------------------- | ------------------------------------------------------------------- | ----------------------------------------------- |
| **Date Parameters** | `@StartDate`, `@EndDate`, `@SinceDate`                              | `WHERE EndDate >= @SinceDate`                   |
| **Identifiers**     | Use consistent logical names (`userId`, `activityId`, `department`) | `userId = PersonNumber`                         |
| **Derived Columns** | Prefix with descriptive noun                                        | `DaysToFirstAttempt`                            |
| **Aliases**         | Always meaningful, not single letters                               | `faa = FactActivityAttempt`, `da = DimActivity` |
| **File Names**      | lowercase, hyphen-separated                                         | `learning_activity_and_performance_patterns.md` |

---

## 2. Parameterization Principles

* Always use parameters for date and domain filtering rather than hardcoding values.
* Default ranges to full periods (e.g., fiscal year or quarter) for repeatability.
* When comparing date ranges, use **inclusive start** / **exclusive end** logic for precision:

  ```
  WHERE AttemptDate >= @StartDate 
    AND AttemptDate < DATEADD(day, 1, @EndDate)
  ```
* Use `@SinceDate` for rolling metrics like “completions since June 2024”.

---

## 3. Performance and Optimization

| Concern                  | Guidance                                                                               |
| ------------------------ | -------------------------------------------------------------------------------------- |
| **Date Formatting**      | Avoid `FORMAT()` for grouping; use computed month key or `CONVERT(CHAR(7), Date, 126)` |
| **Distinct Counts**      | Limit to essential cases; pre-aggregate if possible                                    |
| **Temp Tables vs. CTEs** | Use temp tables for multi-use sets or large joins                                      |
| **Null Handling**        | Always `COALESCE()` dates before comparison                                            |
| **String Matching**      | Use indexed fields or pre-filtered sets when possible                                  |
| **OData Queries**        | Keep `$filter` conditions simple; avoid nested functions                               |
| **REST Calls**           | Limit payload size; use bulk operations where supported (e.g., multi-user assignment)  |

---

## 4. Date and Time Standards

* Default to **ISO week logic** for week-based reporting (`DATEPART(ISO_WEEK, ...)`).
* Define time frames explicitly when crossing fiscal or calendar boundaries.
* Use UTC consistently in REST interactions; convert in reporting layer if needed.
* Create a reusable **Calendar dimension** for consistent week/month mapping.

---

## 5. Joining Strategy

| Join Type        | Usage                                                           |
| ---------------- | --------------------------------------------------------------- |
| **INNER JOIN**   | For required relationships (user → attempt, attempt → activity) |
| **LEFT JOIN**    | When showing unattempted or uncompleted entities                |
| **CROSS APPLY**  | Useful for extracting first/last attempt logic                  |
| **Bridge Joins** | For domains, departments, or multi-assignment mapping           |

**Rule:** Always specify both join direction and rationale in comments or reasoning text for LLM clarity.

---

## 6. Data Validation Checklist

Before accepting query outputs:

1. Compare record counts vs. expected population.
2. Confirm active/inactive user filters are intentional.
3. Validate department and domain joins for duplication.
4. Test with known course codes or user IDs for spot checks.
5. Ensure “Since” filters behave predictably around month boundaries.
6. If using REST/OData, verify the API response includes expected JSON keys.

---

## 7. Consistency Across Contributors

To ensure maintainability:

* **Structure every `.md` file** with identical headers: Purpose → Key Concepts → Reasoning Patterns → Related Guides.
* **Avoid embedding raw SQL** unless illustrating reasoning.
* **Cross-link** to existing guides before creating new ones.
* **Describe intent** before syntax — focus on the “why” behind the logic.
* **Use markdown tables** for all logic summaries (easier for LLM parsing).

---

## 8. Error Handling and Troubleshooting (REST/OData)

| Issue                   | Likely Cause                         | Resolution                                     |
| ----------------------- | ------------------------------------ | ---------------------------------------------- |
| `401/403 Unauthorized`  | Invalid token or missing scope       | Refresh token; check `allapis odataapis` scope |
| `400/422 Bad Request`   | Payload formatting error             | Verify userId/activityId types                 |
| `204 No Content`        | Record not found                     | Confirm valid identifiers                      |
| Slow response / timeout | Excessive joins or unindexed filters | Reduce field set or pre-aggregate data         |

---

## 9. Notes for Contributors

* When adding new examples, describe reasoning, not full SQL.
* If you see recurring date or domain filters across queries, extract them into this guide’s parameter section.
* Document new API quirks or analytics delays here (especially if warehouse sync changes).
* Ensure that new `.md` files reference this one under **Related Guides** — it is the shared standard.
* Treat this file as the “style guide” for both humans and LLMs.

---

## 10. When to Create a New Guide

Create a new `.md` file only if:

* A query introduces a new **conceptual domain** (e.g., certifications, surveys).
* The reasoning does not logically fit any existing section.
* There’s a distinct data source or workflow not covered elsewhere.

Otherwise, extend the relevant section in an existing guide and cross-link it here.

---

## Related Guides

* [sumtotal_data_model_reference.md](./sumtotal_data_model_reference.md)
* [query_reasoning_framework.md](./query_reasoning_framework.md)
* [user_lifecycle_and_org_structure.md](./user_lifecycle_and_org_structure.md)
* [learning_activity_and_performance_patterns.md](./learning_activity_and_performance_patterns.md)
* [content_integrity_and_link_audit_patterns.md](./content_integrity_and_link_audit_patterns.md)

---

**End of File 6 — `query_design_best_practices.md`**
