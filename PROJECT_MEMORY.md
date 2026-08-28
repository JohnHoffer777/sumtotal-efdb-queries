# SQL_TRY Project Memory

This file is the entry point for reusable query-building and investigation guidance. Read it before treating a case-specific SQL file, generated report, or handoff note as a general rule.

## Canonical reading order

1. [`SupportFiles/query_reasoning_framework.md`](SupportFiles/query_reasoning_framework.md) — translate the business question into a metric, audience, grain, data path, and validation plan.
2. [`SupportFiles/sumtotal_data_model_reference.md`](SupportFiles/sumtotal_data_model_reference.md) — confirm entities, keys, source layers, and relationship cardinality.
3. [`SupportFiles/query_design_best_practices.md`](SupportFiles/query_design_best_practices.md) — apply shared date-window, join, aggregation, and QA rules.
4. [`SupportFiles/user_lifecycle_and_org_structure.md`](SupportFiles/user_lifecycle_and_org_structure.md) — define eligibility and the audience before scoring outcomes.
5. [`SupportFiles/user_population_and_import_anomaly_investigations.md`](SupportFiles/user_population_and_import_anomaly_investigations.md) — investigate onboarding changes, active-user jumps, bulk imports, and account-count anomalies.
6. [`SupportFiles/learning_activity_and_performance_patterns.md`](SupportFiles/learning_activity_and_performance_patterns.md) — add launch, attempt, completion, and engagement evidence.
7. [`SupportFiles/content_integrity_and_link_audit_patterns.md`](SupportFiles/content_integrity_and_link_audit_patterns.md) — audit course metadata, ownership, and links.

The traffic-analysis reports, one-off handoffs, and `.sql.md` result patterns remain useful evidence, but they are not the primary source for global definitions.

## Global rules retained from investigations

- Define “active user” every time. Distinguish active-flag account, employment-eligible person, login-enabled account, monthly login user, and engaged learner.
- `Person.CreatedDate` measures account provisioning; `Person.StartDate` measures onboarding. Do not substitute one for the other without an explicit fallback policy.
- Build a distinct person-grain audience before joining event or relationship tables.
- `PERSONDOMAIN`, `USERLOGIN`, `PERSONCOMMUNICATION`, login history, registrations, attempts, and assignments can all multiply people. Deduplicate or preaggregate each source to the intended grain before joining.
- Count raw rows and distinct business entities during QA. Their difference is diagnostic evidence.
- Do not use `ORGANIZATION.PersonCount` as validated headcount until it reconciles to distinct current members.
- In this tenant, join `PersonOptional1.PersonFK = Person.PersonPK`. Older examples that use `PersonOptional1.PersonPK` are incorrect.
- Use the non-`CFR_` base table for current state (`USERLOGIN`, `PERSON`, `PERSONDOMAIN`, and so on). In this tenant, tables beginning `CFR_` are change-audit histories and can contain multiple versions of the same business row.
- Use `USERLOGINHISTORY` for actual login events. `USERLOGIN.UserEnabled` and `LastLoginDate` describe current account state; `COUNT(*)` over a join to either `USERLOGIN` or `CFR_USERLOGIN` is not a valid total-login metric.
- Read `CFR_` audit headers explicitly: `LOGACTION` is the mutation type, `LOGACTIONBY` is the database/application execution identity, `LOGACTIONTM` is the audit timestamp, and `TxnID` groups a transaction. The remaining columns mirror the audited business row.
- A `CFR_` audit actor may be a service principal. `LOGACTIONBY = 'tmbatchimportuser'` proves execution through the batch-import account, not which human uploaded or submitted the file. Confirm the human through import-submission metadata or application/web request logs; login proximity alone is supporting evidence, not attribution.
- Compare partial months through the same elapsed day and use half-open windows (`>= start`, `< endExclusive`).
- A current-membership cohort is survivor-biased for historical analysis. Use snapshots or temporal/audit history when historical population accuracy matters.
- For a count spike, align independent evidence: account creation, employment start, domain assignment, enabled state, login events, and learning activity.
- Group suspicious cohorts by exact day/time and `CreatedBy`, then correlate them to import or interface notifications.
- For uploader investigations, keep an evidence ladder: row audit actor -> job start/completion -> human session/login proximity -> direct request or submission record. Label the result confirmed only when the final link exists.
- Separate observation from inference. A manual batch can be proven from timestamps and job evidence; whether it was authorized requires confirmation from the job owner.
- Do not perform destructive remediation until the affected population and import intent are validated.

## Known documentation cautions

- `SupportFiles/sumtotal_tables_joins_notes_UPDATED.md` and `SupportFiles/sumtotal_tables_joins_notes_UPDATED (1).md` are byte-for-byte duplicates as of 2026-07-22. Treat them as legacy working notes, not two independent authorities.
- Earlier versions of the duplicate legacy notes mislabeled joined row counts as total logins and treated `CFR_USERLOGIN` as current state. Both copies were corrected on 2026-07-22; preserve the rule: `USERLOGIN` is current state, `USERLOGINHISTORY` contains login events, and `CFR_USERLOGIN` is mutation history.
- Some older guide sections contain legacy appendices and malformed Markdown fences. Prefer the canonical rules in this file and the dedicated population-anomaly playbook when wording conflicts.
- Generated `traffic_report.md` files describe a specific extraction window and should not silently redefine global user or session metrics.

## Memory-update rule

After an investigation reveals a reusable definition, join hazard, validation step, or interpretation rule:

1. update the most specific canonical guide;
2. add a cross-reference here only if the lesson affects multiple question types;
3. retain case-specific counts only when they provide a useful regression baseline;
4. record the snapshot date and distinguish tenant-specific facts from general rules;
5. do not leave the lesson only in a chat response or generated report.
