Here’s **File 1 of 6** — the cornerstone reference for all other guides.
It’s concise, designed for both LLM parsing and contributor clarity.

---

# `sumtotal_data_model_reference.md`

## Purpose

Define the **SumTotal data architecture**—the entities, identifiers, and relationships that every query or API interaction depends on.  
All other guides assume this as the reference point for how user, activity, attempt, **assignment/requirement**, and **compliance** data connect across **Transactional**, **Analytics**, and **OData/REST** layers. :contentReference[oaicite:0]{index=0}

---

## 1) Core Data Layers

| Layer             | Description                                                                  | Typical Use                                                                 |
| ----------------- | ---------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| **Transactional** | Classic LMS tables (`Person`, `TBL_TMX_ACTIVITY`, attempts/registrations).   | Raw source for user, course, roster/attendance, and lifecycle logic.        |
| **CFR audit**     | `CFR_`-prefixed audit tables mirroring transactional rows plus audit headers. | Mutation history, actor/time correlation, and transaction reconstruction. |
| **Analytics**     | Star/mart schemas (e.g., `Analytics.DimActivity`, `Analytics.Fact…`).        | Trend reporting, compliance rollups, MoM/quarterly KPIs, curated marts.     |
| **OData**         | Entity sets under `/odata/api/`.                                             | Lightweight queries for users, activities, transcripts, registrations.      |
| **REST API**      | JSON endpoints under `/apis/api/v1` and `/apis/api/v2`.                      | **Assign**, **register**, **roster (ILT)**, **progress**, **complete**.     |

Refs: overview and examples appear throughout our notes and API brief. 

---

## 2) Primary Entities and Keys

| Entity / Set                        | Primary Key       | Key Fields (sample)                                                                                                 | Notes |
| ----------------------------------- | ----------------- | -------------------------------------------------------------------------------------------------------------------- | ----- |
| **Person**                          | `PersonPK`        | `PersonNumber` (userId), `StartDate`, `EndDate`, `Active`, `StatusCode`                                             | `PersonNumber` is the **userId** used in our REST calls. :contentReference[oaicite:2]{index=2} |
| **USERLOGIN**                       | `PersonFK`        | `UserName`, `UserEnabled`, `LastLoginDate`, `CurrentDomainFK`, `CurrentRoleFK`                                     | Current login-account state; aggregate by person if validating cardinality. |
| **USERLOGINHISTORY**                | `UserLoginHistoryPK` | `PersonFK`, `LoginDate`, `Valid`, `ClientIP`, `SessionID`                                                       | Authentication-event history; it does not record every application action. |
| **CFR_* audit table**               | `Tbl_Pk`          | `LOGACTION`, `LOGACTIONBY`, `LOGACTIONTM`, `TxnID`, mirrored business columns                                      | Historical mutations. Do not use as a current-state replacement for the matching base table. |
| **PersonOptional1**               | *(no PK — uses FK)* | `PersonFK`, `Text3 = Division`, `Text5 = Department`, other `Text*` / `Date*` / `Ind*` fields | Extended attributes. Joins via `PersonOptional1.PersonFK = Person.PersonPK`.            |
| **TBL_TMX_ACTIVITY**                | `Activity_PK`     | `Code`, `Name`, `Active`, `launchURL`                                                                                | Source of truth for activity metadata. :contentReference[oaicite:3]{index=3} |
| **Analytics.DimActivity**           | `DimActivityId`   | `SourceID` (→ `Activity_PK`), `ActivityCode`, `ActivityName`, `Active`, `ActivityPrimaryDomain`, `launchURL`        | Bridges analytics ↔ transactional. :contentReference[oaicite:4]{index=4} |
| **Analytics.FactActivityAttempt**   | (Fact grain)      | `DimActivityId`, `EmpFK` (→ `PersonPK`), `StartDate`, `EndDate`, `CompletionStatus`, `Score`                         | Attempts/completions for reporting. :contentReference[oaicite:5]{index=5} |
| **OData Transcript**                | (entity rows)     | `PersonId` (→ `PersonPK`), `ActivityId` (→ `Activity_PK`), `CompletionStatus`, `CompletionDate`, `Score`             | Live completion checks. :contentReference[oaicite:6]{index=6} |
| **OData Registration**              | (entity rows)     | `PersonId`, `ActivityId`, `RegStatus`, `RegDate`                                                                     | Represents enrollment/active attempt. :contentReference[oaicite:7]{index=7} |
| **Assignment (REST action)**        | N/A               | Assign activity to user; does **not** create a registration/attempt                                                  | See REST endpoints; assignment ≠ registration. :contentReference[oaicite:8]{index=8} |
| **Roster (REST ILT)**               | N/A               | `PUT /apis/api/v1/roster/{activityId}/users` adds user(s) to ILT roster                                             | Often required before marking complete for ILT. :contentReference[oaicite:9]{index=9} |
| **Compliance Mart (Analytics)**     | Marted views/facts| `DimEmployeeId`, `RequirementStatus` (e.g., `Overdue`), month keys, division/department attributes                    | Used in our *Division Monthly Training Compliance* pattern. :contentReference[oaicite:10]{index=10}|


> The exact table names for compliance vary by tenant’s analytics deployment; our queries treat them as curated marts feeding *audience → scoring → monthly pivot* steps. :contentReference[oaicite:11]{index=11}

---

## 3) Identifier Mapping

| Context                  | Name                           | Maps To                                       | Description |
| ------------------------ | ------------------------------ | --------------------------------------------- | ----------- |
| **REST userId**          | `Person.PersonNumber`          | Stable external identifier (string)           | Preferred in our tenant. :contentReference[oaicite:12]{index=12} |
| **REST activityId**      | `TBL_TMX_ACTIVITY.Activity_PK` | Numeric ID for REST calls                     | :contentReference[oaicite:13]{index=13} |
| **Analytics source key** | `DimActivity.SourceID`         | Back to transactional `Activity_PK`           | :contentReference[oaicite:14]{index=14} |
| **OData Activity Id**    | `Activity.ActivityId` or `Id`  | Field name varies by tenant; probe a sample   | :contentReference[oaicite:15]{index=15} |
| **OData Person Id**      | `Person.PersonPK`              | Used in `Transcript` filters                  | :contentReference[oaicite:16]{index=16} |

---

## 4) Standard Joins and Relationships

| Join / Relationship                                                     | Description |
| ---------------------------------------------------------------------- | ----------- |
| `Person.PersonPK = FactActivityAttempt.EmpFK`                          | Attempts → users. :contentReference[oaicite:17]{index=17} |
| `FactActivityAttempt.DimActivityId = DimActivity.DimActivityId`        | Attempts → activity metadata. :contentReference[oaicite:18]{index=18} |
| `DimActivity.SourceID = TBL_TMX_ACTIVITY.Activity_PK`                  | Analytics ↔ transactional bridge. :contentReference[oaicite:19]{index=19} |
| `Transcript.PersonId = Person.PersonPK`                                | OData completions ↔ users. :contentReference[oaicite:20]{index=20} |
| `Transcript.ActivityId = TBL_TMX_ACTIVITY.Activity_PK`                 | OData ↔ transactional activity. :contentReference[oaicite:21]{index=21} |
| **Assignment → Registration → Attempt → Transcript**                   | **Lifecycle:** assign (intent) → register (enrollment) → attempt (progress) → transcript (outcome). Assignment alone can’t be completed. :contentReference[oaicite:22]{index=22} |
| **Roster (ILT)** → Registration/Attempt                                | For ILT, add to **roster** before completion updates; then progress/completion reflect correctly. :contentReference[oaicite:23]{index=23} |

---

## 5) Compliance & Requirement Concepts (Analytics Marts)

These are the marts/fields our compliance queries rely on (names abstracted because vendors differ by tenant, but the **semantics** are consistent):

| Concept                         | Typical Field(s) / Role                                                                                                      | Notes |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- | ----- |
| **Audience (In-scope set)**     | Employee dimension keys, org/Division, month keys                                                                            | Build the **eligible population** first (e.g., per Division & month), then score it. :contentReference[oaicite:24]{index=24} |
| **Requirement Status**          | `RequirementStatus` values such as `Overdue`, `Complete`, `Not Due`, `Waived`                                                | Used for per-employee scoring and division rollups. :contentReference[oaicite:25]{index=25} |
| **Monthly Compliance Ratio**    | Pre-aggregated or derived metric by Division × Month                                                                         | We pivot to Jan–Oct columns and fill null months to 1.0000 by design. :contentReference[oaicite:26]{index=26} |
| **Overall (All-period) Score**  | Employee-level aggregation across the evaluation window (e.g., “100% complete” vs “≥1 overdue”)                              | Calculated at **employee grain**, then rolled to Division (fixed in our latest query). :contentReference[oaicite:27]{index=27} |

> Anchor principle: **Audience first, then status scoring** → then monthly and overall rollups. This prevents inflated denominators and aligns with our reasoning framework. :contentReference[oaicite:28]{index=28}

---

## 6) ILT & Action Semantics (REST)

| Action            | Endpoint (example)                                              | Purpose / Gotcha |
| ----------------- | ----------------------------------------------------------------| ---------------- |
| **Assign**        | `POST /apis/api/v1/assignments/activities/{activityId}/users`   | Creates managerial intent; **does not** register the user. :contentReference[oaicite:29]{index=29} |
| **Register**      | `PUT /apis/api/v1/users/{userId}/activities/{activityId}/register` | Creates an attempt/registration; enables progress updates. :contentReference[oaicite:30]{index=30} |
| **Mark Complete** | `PATCH /apis/api/v1/users/{userId}/activities/{activityId}/user-progress` | Requires an existing registration/attempt. :contentReference[oaicite:31]{index=31} |
| **Roster (ILT)**  | `PUT /apis/api/v1/roster/{activityId}/users`                    | Add to ILT roster; often required before completion. :contentReference[oaicite:32]{index=32} |
| **Verify**        | `GET /apis/api/v1/users/{userId}/activities/{activityId}/progress/details` or OData `Transcript`      | Read back progress/outcome.  |

---

## 7) Key Field Glossary

| Field                        | Meaning / Usage                                                                 |
| ---------------------------- | ------------------------------------------------------------------------------- |
| `PersonNumber`               | External employee ID; **REST userId** in our tenant. :contentReference[oaicite:34]{index=34}     |
| `ActivityCode` / `Code`      | Human-readable course key. :contentReference[oaicite:35]{index=35}                                |
| `Activity_PK` / `ActivityId` | Numeric course ID (transactional / OData). :contentReference[oaicite:36]{index=36}                |
| `StartDate` / `EndDate`      | Attempt boundaries (use `EndDate` for completion date). :contentReference[oaicite:37]{index=37}   |
| `CompletionStatus`           | `0/1` or `'Not Completed'/'Completed'` depending on layer. :contentReference[oaicite:38]{index=38} |
| `RequirementStatus`          | Compliance status (e.g., `Overdue`) in analytics marts. :contentReference[oaicite:39]{index=39} |
| `Text5`                      | Often “Department” in extended `PersonOptional1`. :contentReference[oaicite:40]{index=40}         |

---

## 8) Data Model Pitfalls

* **Assignment ≠ Registration**: you can’t mark complete without a registration/attempt (and for ILT, roster membership). :contentReference[oaicite:41]{index=41}  
* **`CFR_` means audit history in this tenant**: use the non-`CFR_` table for current state. Audit rows can repeat the same business key after inserts and updates.
* **Audit actor is not always a person**: `LOGACTIONBY` can be a service principal such as `tmbatchimportuser`. It identifies the executor seen by the database, not necessarily the human who initiated a manual job.
* **Login is not action attribution**: `USERLOGINHISTORY` can place an administrator in a session near a job start, but confirmation requires import-submission metadata or application/web logs tying that session to the request.
* **Analytics lag vs. OData freshness**: warehouse sync delays vs. live Transcript outcomes. Cross-check when auditing. :contentReference[oaicite:42]{index=42}  
* **Tenant variance in OData fields**: `ActivityId` vs `Id`, `ActivityCode` vs `Code`—probe one row to map fields. :contentReference[oaicite:43]{index=43}  
* **Eligibility inflation**: build the **audience first** in compliance rollups, then score statuses (avoid counting out-of-scope users). :contentReference[oaicite:44]{index=44}  
* **Domain/department joins**: mind duplication; follow our join & validation checklists. :contentReference[oaicite:45]{index=45}

---

## 9) Cross-Guide Pointers

* How to reason from business question → data path: **`query_reasoning_framework.md`**. :contentReference[oaicite:46]{index=46}  
* Patterns for attempts/completions/trends: **`learning_activity_and_performance_patterns.md`**. :contentReference[oaicite:47]{index=47}  
* Content/link audits for WBTs: **`content_integrity_and_link_audit_patterns.md`**. :contentReference[oaicite:48]{index=48}  
* Team standards, validation, perf tips: **`query_design_best_practices.md`**. :contentReference[oaicite:49]{index=49}  
* Division-level monthly compliance blueprint (audience→scoring→pivot): **`Divison_Monthly_Training_Compliance.sql.md`**. :contentReference[oaicite:50]{index=50}

---

**End of File 1 — `sumtotal_data_model_reference.md`**

---

# Appendix A — Original Data Model Details and Relationships (from prior guide)

Here’s **File 1 of 6** — the cornerstone reference for all other guides.
It’s concise, designed for both LLM parsing and contributor clarity.

---

# `sumtotal_data_model_reference.md`

## Purpose

Defines the **SumTotal data architecture**—the entities, identifiers, and relationships that every query or API interaction depends on.
All other guides assume this as the reference point for how user, activity, and attempt data connect across **Transactional**, **Analytics**, and **OData/REST** layers.

---

## 1. Core Data Layers

| Layer             | Description                                                            | Typical Use                                                    |
| ----------------- | ---------------------------------------------------------------------- | -------------------------------------------------------------- |
| **Transactional** | Legacy LMS tables (`Person`, `TBL_TMX_ACTIVITY`, etc.)                 | Raw source for user and course data                            |
| **Analytics**     | Star schema (`Analytics.DimActivity`, `Analytics.FactActivityAttempt`) | Reporting, dashboards, and performance metrics                 |
| **OData**         | Entity sets exposed via `/odata/api/`                                  | Lightweight query interface for users, activities, transcripts |
| **REST API**      | JSON-based endpoints under `/apis/api/v1` and `/apis/api/v2`           | Assign, register, complete, and manage users/activities        |

---

## 2. Primary Entities and Keys

| Entity                            | Primary Key     | Key Fields                                                              | Notes                                              |
| --------------------------------- | --------------- | ----------------------------------------------------------------------- | -------------------------------------------------- |
| **Person**                        | `PersonPK`      | `PersonNumber`, `FullName`, `StartDate`, `EndDate`, `Active`            | `PersonNumber` acts as `userId` in REST API calls. |
| **PersonOptional1**               | *(no PK — uses FK)* | `PersonFK`, `Text3 = Division`, `Text5 = Department`, other `Text*` / `Date*` / `Ind*` fields | Extended attributes for each person.  Joins via `PersonOptional1.PersonFK = Person.PersonPK`. |
| **TBL_TMX_ACTIVITY**              | `Activity_PK`   | `Code`, `Name`, `Active`, `launchURL`                                   | Source of truth for activity metadata.             |
| **Analytics.DimActivity**         | `DimActivityId` | `SourceID`, `ActivityCode`, `ActivityName`, `Active`                    | `SourceID` maps to transactional `Activity_PK`.    |
| **Analytics.FactActivityAttempt** | (Composite)     | `DimActivityId`, `StartDate`, `EndDate`, `CompletionStatus`, `Score`    | One row per user attempt.                          |
| **Transcript (OData)**            | N/A             | `PersonId`, `ActivityId`, `CompletionStatus`, `CompletionDate`, `Score` | Mirrors completion data in Analytics.              |
| **Registration (OData)**          | N/A             | `PersonId`, `ActivityId`, `RegStatus`, `RegDate`                        | Represents active enrollment.                      |

---

## 3. Identifier Mapping

| Context                  | Name                           | Maps To                                       | Description |
| ------------------------ | ------------------------------ | --------------------------------------------- | ----------- |
| **REST API userId**      | `Person.PersonNumber`          | Stable external identifier (string)           |             |
| **REST API activityId**  | `TBL_TMX_ACTIVITY.Activity_PK` | Numeric ID for REST calls                     |             |
| **Analytics source key** | `DimActivity.SourceID`         | Links Analytics back to transactional         |             |
| **OData ActivityId**     | `Activity.ActivityId` or `Id`  | Field name varies by tenant; probe sample row |             |
| **OData PersonId**       | `Person.PersonPK`              | Used in Transcript filters                    |             |

---

## 4. Standard Joins and Relationships

| Join                                                            | Description                                |
| --------------------------------------------------------------- | ------------------------------------------ |
| `Person.PersonPK = FactActivityAttempt.EmpFK`                   | Links attempts to users                    |
| `FactActivityAttempt.DimActivityId = DimActivity.DimActivityId` | Connects attempts to activity metadata     |
| `DimActivity.SourceID = TBL_TMX_ACTIVITY.Activity_PK`           | Bridges analytics and transactional layers |
| `Transcript.PersonId = Person.PersonPK`                         | Maps OData completions to user record      |
| `Transcript.ActivityId = TBL_TMX_ACTIVITY.Activity_PK`          | Links OData to transactional activity      |

---

## 5. Common Relationships (Conceptual)

* **User → Attempt → Activity**: the standard chain for completions and reporting.
* **Assignment → Registration → Attempt**: REST lifecycle. Assign creates intent; Register creates record; Attempt logs activity.
* **Domain → Person**: defines visibility, organizational context, and learning domain filters.
* **Transcript ↔ Analytics.FactActivityAttempt**: contain similar completion data; OData is live, Analytics is warehouse-synced.

---

## 6. Key Field Glossary

| Field                        | Meaning                                           |
| ---------------------------- | ------------------------------------------------- |
| `PersonNumber`               | External employee ID; used as `userId`            |
| `ActivityCode` / `Code`      | Human-readable course key                         |
| `Activity_PK` / `ActivityId` | Numeric course ID                                 |
| `StartDate` / `EndDate`      | Attempt time boundaries                           |
| `CompletionStatus`           | Status indicator (0 = not started, 1 = completed) |
| `Score`                      | Numeric or pass/fail metric                       |
| `Text5`                      | Often used for Department in extended schema      |

---

## 7. Data Model Pitfalls

* Field names vary across layers (`Code` vs. `ActivityCode`, `ActivityId` vs. `Id`).
* Analytics data lags by sync interval; OData reflects near-real-time status.
* Assignment does **not** equal registration—no attempt record until registration occurs.
* `FORMAT()` on large datasets causes performance degradation; use date keys instead.
* Multi-domain users require `PersonDomain` filtering to avoid double counting.

---

## 8. Expansion Notes

* When adding new entities (e.g., `TBL_TMX_DOMAIN`, `TaxNode`), maintain this format: **Purpose → Key Fields → Relationships → Notes**.
* Keep identifiers consistent across files (`userId`, `activityId`, etc.).
* If your queries rely on derived dimensions (e.g., “TrainingCategory”), document those as virtual joins here.

---

## Related Guides

* [query_reasoning_framework.md](./query_reasoning_framework.md)
* [user_lifecycle_and_org_structure.md](./user_lifecycle_and_org_structure.md)
* [learning_activity_and_performance_patterns.md](./learning_activity_and_performance_patterns.md)
* [content_integrity_and_link_audit_patterns.md](./content_integrity_and_link_audit_patterns.md)
* [query_design_best_practices.md](./query_design_best_practices.md)

---

**End of File 1 — `sumtotal_data_model_reference.md`**
