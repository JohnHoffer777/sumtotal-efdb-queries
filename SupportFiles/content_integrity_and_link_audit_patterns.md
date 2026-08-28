# content_integrity_and_link_audit_patterns.md

> How to evaluate learning content quality, ownership, and lifecycle status across SumTotal—covering link integrity, metadata audits, and sustainment/deprecation candidates.

---

## Purpose

This guide consolidates patterns for identifying **broken content**, **stale metadata**, and **ownership gaps** in SumTotal course data.  
It now also covers **sustainment** (age-based content reviews) and **deprecation candidates**, based on additional contributed SQL patterns.

---

## Contents
1. Why content audits matter  
2. Core entities and joins  
3. Link integrity checks (URLs and launch paths)  
4. Metadata integrity (labels, owners, categories)  
5. Sustainment & deprecation candidates (NEW)  
6. Audit sampling and automation  
7. Remediation workflows

---

## 1) Why Content Audits Matter

- Broken or stale content blocks completions and lowers compliance rates.  
- Missing owners mean no one is accountable for updates.  
- Overlapping or duplicate courses confuse learners.  
- Regular review cycles sustain platform hygiene and reduce remediation firefighting.

---

## 2) Core Entities and Joins

| Entity / Source | Purpose | Key Fields |
| ---------------- | -------- | ----------- |
| `TBL_TMX_ACTIVITY` | Master activity definitions | `Activity_PK`, `Code`, `Name`, `Active`, `launchURL` |
| `Analytics.DimActivity` | Analytics-friendly metadata | `DimActivityId`, `SourceID`, `ActivityName`, `Active`, `ActivityPrimaryDomain` |
| `ActivityLabel` / `ActivityLabelJoin` | Custom labels | `LabelName`, `LabelType` |
| `DimEmployee` (as owner) | Content owner link | `OwnerEmployeeSourceId → DimEmployee.FullName` |
| `FactActivityAttempt` | Optional check for active usage | helps find unused or orphaned content |

---

## 3) Link Integrity Checks

### 3.1 Detect missing or malformed launch URLs
```sql
SELECT Activity_PK, Code, Name, launchURL
FROM dbo.TBL_TMX_ACTIVITY
WHERE (launchURL IS NULL OR launchURL = '' OR launchURL LIKE '%404%' OR launchURL LIKE '%file://%');
3.2 Validate link domain consistency
Flag any course pointing to a non-approved domain:

sql

SELECT Activity_PK, Code, launchURL
FROM dbo.TBL_TMX_ACTIVITY
WHERE launchURL NOT LIKE 'https://lms.company.com/%'
  AND launchURL NOT LIKE 'https://content.partner.com/%';
3.3 OData or API verification
bash

GET /odata/api/Activity?$filter=Active eq true&$select=Id,Code,LaunchURL
Export to CSV and run external link checks via scripting or Excel’s WEBSERVICE() validation.

4) Metadata Integrity (Labels, Owners, Categories)
4.1 Missing owner review
sql

SELECT a.Activity_PK, a.Code, a.Name
FROM dbo.TBL_TMX_ACTIVITY a
LEFT JOIN Analytics.DimEmployee e
  ON e.SourceID = a.OwnerEmployeeSourceId
WHERE e.FullName IS NULL OR e.FullName = '';
4.2 Label coverage check
sql

SELECT a.Activity_PK, a.Code, COUNT(alj.LabelId) AS LabelCount
FROM dbo.TBL_TMX_ACTIVITY a
LEFT JOIN dbo.ActivityLabelJoin alj ON alj.ActivityId = a.Activity_PK
GROUP BY a.Activity_PK, a.Code
HAVING COUNT(alj.LabelId) = 0;
4.3 Inactive activity metadata sanity
sql

SELECT Activity_PK, Code, Name, Active, LastUpdateDate
FROM dbo.TBL_TMX_ACTIVITY
WHERE Active = 0 AND DATEDIFF(year, LastUpdateDate, GETDATE()) >= 1;
5) Sustainment & Deprecation Candidates ✅ (New)
These additions extend the earlier integrity framework to handle long-term content governance, based on prior activity-review and LMS-sustainment queries.

5.1 Sustained review logic
Identify courses that are technically active but have not been reviewed or launched in the past N years.

sql

DECLARE @YearsThreshold int = 2;

SELECT
  a.Activity_PK,
  a.Code,
  a.Name,
  a.Active,
  a.LastUpdateDate,
  e.FullName AS OwnerName,
  al.LabelName,
  COUNT(fa.EmpFK) AS RecentAttempts
FROM dbo.TBL_TMX_ACTIVITY a
LEFT JOIN Analytics.DimEmployee e ON e.SourceID = a.OwnerEmployeeSourceId
LEFT JOIN dbo.ActivityLabelJoin alj ON alj.ActivityId = a.Activity_PK
LEFT JOIN dbo.ActivityLabel al ON al.LabelId = alj.LabelId
LEFT JOIN Analytics.FactActivityAttempt fa
       ON fa.DimActivityId = (SELECT TOP 1 DimActivityId FROM Analytics.DimActivity da WHERE da.SourceID = a.Activity_PK)
       AND fa.EndDate >= DATEADD(year, -@YearsThreshold, GETDATE())
WHERE a.Active = 1
GROUP BY a.Activity_PK, a.Code, a.Name, a.Active, a.LastUpdateDate, e.FullName, al.LabelName
HAVING COUNT(fa.EmpFK) = 0
   OR a.LastUpdateDate < DATEADD(year, -@YearsThreshold, GETDATE());
Interpretation: these are sustainment candidates — keep or retire after review.

5.2 Deprecation candidate logic
sql

SELECT
  a.Activity_PK,
  a.Code,
  a.Name,
  a.Active,
  a.LastUpdateDate,
  e.FullName AS OwnerName
FROM dbo.TBL_TMX_ACTIVITY a
LEFT JOIN Analytics.DimEmployee e ON e.SourceID = a.OwnerEmployeeSourceId
WHERE a.Active = 0
  AND a.LastUpdateDate < DATEADD(year, -3, GETDATE());
These are archival/deprecation candidates — inactive for >3 years.

5.3 Review table pattern
For sustainable audits, materialize results to a review table:

sql

SELECT
  GETDATE() AS SnapshotDate,
  a.Activity_PK,
  a.Code,
  a.Name,
  a.Active,
  a.LastUpdateDate,
  e.FullName AS OwnerName,
  CASE WHEN a.Active = 0 THEN 'Inactive'
       WHEN DATEDIFF(year, a.LastUpdateDate, GETDATE()) > 2 THEN 'Needs Review'
       ELSE 'Current'
  END AS ReviewStatus
INTO #ActivityReviewSnapshot
FROM dbo.TBL_TMX_ACTIVITY a
LEFT JOIN Analytics.DimEmployee e ON e.SourceID = a.OwnerEmployeeSourceId;
6) Audit Sampling and Automation
Task	Frequency	Delivery
Link check	Monthly	Export launch URLs and run automated HTTP tests.
Owner/Label audit	Quarterly	Review missing owner/label counts.
Sustainment snapshot	Semi-annual	Run sustainment queries, flag “Needs Review”.
Deprecation audit	Annual	Archive or mark inactive content beyond 3-year threshold.

For automation, wrap queries in stored procedures or schedule via Power BI dataset refresh.

7) Remediation Workflows
Identify — Run integrity and sustainment queries, export flagged rows.

Assign — Each division’s content owner receives their flagged set.

Verify — Owner validates URL, metadata, and relevance.

Resolve — Update in LMS or request archival.

Log — Save results to an audit table for longitudinal tracking.

Key Takeaways
Keep launch paths clean, owners identified, and review cadence explicit.

Use sustainment metrics to prevent stale content before it impacts compliance.

Archive inactive material regularly; “Active=0 + 3 years old” is the default trigger.

Integrate owner/label audits into compliance dashboards for unified governance visibility.

End of file — content_integrity_and_link_audit_patterns.md

---

# Appendix A — Legacy Link and Content Audit Patterns (from prior guide)

Here’s **File 5 of 6 — `content_integrity_and_link_audit_patterns.md`**.
This one captures reasoning for **content validation**—detecting broken, external, or non-compliant links in course descriptions or CBT launch paths.

---

# `content_integrity_and_link_audit_patterns.md`

## Purpose

Provide reasoning structures for maintaining **content quality and compliance** in SumTotal.
Covers how to conceptually detect, audit, and categorize broken or non-approved links in activity metadata (`CBTPath`, `ActivityDesc`, `launchURL`).

---

## 1. Core Entities

| Table / Entity            | Role                        | Key Fields                                                           |
| ------------------------- | --------------------------- | -------------------------------------------------------------------- |
| **TBL_TMX_ACTIVITY**      | Course master               | `Activity_PK`, `Code`, `Name`, `launchURL`, `ActivityDesc`, `Active` |
| **TBL_TMX_ACTCBT**        | CBT content linkage         | `ActivityFK`, `CBTPath`, `LaunchMtd`, `CbtFileSize`, `CbtVersion`    |
| **Analytics.DimActivity** | Reporting dimension         | `ActivityCode`, `launchURL`, `ActivityPrimaryDomain`                 |
| **OData Activity**        | API mirror of course master | `ActivityId`, `Code`, `Name`, `Url`                                  |

---

## 2. Key Content Fields to Monitor

| Field                   | Purpose                                  | Common Issues                                            |
| ----------------------- | ---------------------------------------- | -------------------------------------------------------- |
| `CBTPath`               | Launch file or URL for web-based content | Overlength URLs, external SharePoint links, broken paths |
| `ActivityDesc`          | HTML/text description of activity        | Embedded links to expired SharePoint docs                |
| `launchURL`             | Primary launch link for WBTs             | Missing HTTPS, outdated domains                          |
| `ActivityPrimaryDomain` | Category of training                     | Helps segment audits (e.g., “PPD Central” content only)  |

---

## 3. Audit Reasoning Patterns

| Business Question                                      | Reasoning Summary                                                                     |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------- |
| **“Which activities reference PPD Central?”**          | Search for `'ppdcentral'` within `ActivityDesc` or `CBTPath`.                         |
| **“List all external URLs used in launch paths.”**     | Filter `CBTPath` starting with `'http'` and not containing approved internal domains. |
| **“Find broken or excessively long launch paths.”**    | Flag where `LEN(CBTPath) > 255` or `CBTPath` IS NULL.                                 |
| **“Identify activities linking to GxP repositories.”** | Search for `'gxp'` or domain keywords in description or path.                         |
| **“Which courses have no valid launch link?”**         | `launchURL IS NULL` or inactive activity with missing CBTPath.                        |

---

## 4. Conceptual Extraction Logic

When detecting URLs or link fragments, think in stages:

```
1. Select content fields (CBTPath, ActivityDesc)
2. Locate substring patterns ('http', 'https', 'ppdcentral', 'sharepoint', etc.)
3. Parse for domain fragments using CHARINDEX or regex equivalent
4. Flag entries violating link or length policies
5. Output activity identifiers and offending link
```

**Output columns (conceptual):**

* `ActivityCode`
* `ActivityName`
* `DetectedLink`
* `IssueType` (e.g., Broken, External, Overlength)

---

## 5. Risk Categories

| Category                      | Detection Cue                                           | Example                        |
| ----------------------------- | ------------------------------------------------------- | ------------------------------ |
| **Broken Link**               | `launchURL` or `CBTPath` points to 404 / missing target | Inactive SharePoint doc        |
| **External Domain**           | URL not matching approved company domains               | `https://drive.google.com/...` |
| **Overlength URL**            | `LEN(CBTPath) > 255`                                    | Storage truncation risk        |
| **Duplicate Launch Target**   | Same URL across multiple courses                        | Consolidate or de-duplicate    |
| **Inactive Course With Link** | `Active = 0` but `CBTPath` present                      | Retire or archive link         |

---

## 6. Link Audit Flow

Conceptual workflow for building link reports:

```
Activity → CBT metadata → Launch Path or Description → String Match → Flag
```

You can chain filters for:

* Specific domain (`ppdcentral`, `thermofisher`)
* URL structure (`http:` vs `https:`)
* Launch method (`LaunchMtd = -19` for Generic Document)
* Path validity (non-null, reasonable length)

---

## 7. Practical Use Cases

| Scenario                           | Reasoning Pattern                                                                                           |
| ---------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| **PPD Central Content Validation** | Identify all `CBTPath` or `ActivityDesc` values containing `'ppdcentral'`; export for content owner review. |
| **GxP Link Identification**        | Search for `'gxp'` or `'validation'` keywords in descriptions; cross-check against approved code list.      |
| **External URL Control**           | Maintain list of internal domains; flag all links not matching.                                             |
| **Launch Path QA**                 | Report on `CBTPath` length distribution; investigate outliers above 255 chars.                              |

---

## 8. Preventive and Remediation Notes

* For any flagged URL, validate manually or via a URL checker before removal.
* Use analytics data to prioritize frequently used activities with bad links.
* For REST-created web activities, ensure `launchMtd = -19` (Generic Document) is set properly.
* Maintain an “approved domain whitelist” for automation scripts.

---

## 9. Notes for Contributors

* Add new audit checks here before embedding them in automation (e.g., a script scanning CBTPath).
* Keep **keyword lists** (`ppdcentral`, `gxp`, etc.) current and centralized in this doc.
* If you introduce Python or REST-based link validators, describe their logic here for the LLM to reason about them conceptually.
* Avoid embedding full query syntax—focus on detection reasoning only.

---

## Related Guides

* [sumtotal_data_model_reference.md](./sumtotal_data_model_reference.md)
* [query_reasoning_framework.md](./query_reasoning_framework.md)
* [learning_activity_and_performance_patterns.md](./learning_activity_and_performance_patterns.md)
* [query_design_best_practices.md](./query_design_best_practices.md)

---

**End of File 5 — `content_integrity_and_link_audit_patterns.md`**

---
