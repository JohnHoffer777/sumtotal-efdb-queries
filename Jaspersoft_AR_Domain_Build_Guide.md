# Jaspersoft AR Domain Build Guide for Audience Rule Audit

## Purpose

This guide explains how to build a JasperReports Server / Jaspersoft Advanced Reporting domain that answers:

`Who changed the audience rules that caused training to be assigned through an audience?`

It is written for both:

- a human admin building or repairing the domain
- an LLM editing exported domain XML directly

The goal is to avoid repeated click-and-drag work in the domain designer.

## Proven Outcome

Using the domain structure described below, we were able to produce an AR query that resolved:

- `LOGACTIONBY`
- person identity
- Workday ID
- audience name
- rule ID
- action timestamp
- transaction ID

That query successfully identified the user who made the audience rule change.

## Core Principle

There are two separate questions, and they use different audit paths:

### 1. Who associated activities to an audience?

Use:

- `CFR_TMX_ACTAUDREQ`

### 2. Who changed the audience rule structure so the audience applied broadly?

Use:

- `CFR_TMX_RULESETAUD`
- `CFR_TMX_RULESETRULE`
- actor resolution through `CFR_USERLOGIN -> PERSON -> PERSONOPTIONAL1`

This guide focuses on question 2.

## Working Join Trees

Keep the domain simple and use two join trees only.

### JoinTree_1

Use for activity-to-audience audit:

- `CFR_TMX_ACTAUDREQ`
- `TBL_TMX_AUDIENCE`
- `TBL_TMX_ACTIVITY`
- `PERSON`

Joins:

- `CFR_TMX_ACTAUDREQ.AudienceFK = TBL_TMX_AUDIENCE.Aud_PK`
- `CFR_TMX_ACTAUDREQ.ActivityFK = TBL_TMX_ACTIVITY.Activity_PK`
- `CFR_TMX_ACTAUDREQ.OwnerFK = PERSON.PersonPK`

### JoinTree_2

Use for audience-rule audit:

- `CFR_TMX_RULESETAUD`
- `TBL_TMX_AUDIENCE_1`
- `CFR_TMX_RULESETRULE`
- `TBL_TMX_RULE`
- `CFR_USERLOGIN`
- `PERSON_1`
- `PERSONOPTIONAL1`

Joins:

- `CFR_TMX_RULESETAUD.RuleSetAudience_AudienceFK = TBL_TMX_AUDIENCE_1.Aud_PK`
- `CFR_TMX_RULESETAUD.RuleSetAudience_RuleSetFK = CFR_TMX_RULESETRULE.RuleSetRule_RuleSetFK`
- `CFR_TMX_RULESETRULE.RuleSetRule_RuleFK = TBL_TMX_RULE.Rule_PK`
- `CFR_TMX_RULESETAUD.LOGACTIONBY = CFR_USERLOGIN.UserName`
- `CFR_USERLOGIN.PersonFK = PERSON_1.PersonPK`
- `PERSON_1.PersonPK = PERSONOPTIONAL1.PersonFK`

## Important Correction

One join that looks plausible is wrong:

Wrong:

- `CFR_TMX_RULESETAUD.RuleSetAudience_RuleSetFK = CFR_TMX_RULESETRULE.RuleSetRule_RuleFK`

Correct:

- `CFR_TMX_RULESETAUD.RuleSetAudience_RuleSetFK = CFR_TMX_RULESETRULE.RuleSetRule_RuleSetFK`

Reason:

- `RuleSetAudience_RuleSetFK` is a ruleset ID
- `RuleSetRule_RuleSetFK` is also a ruleset ID
- `RuleSetRule_RuleFK` is a rule ID, not a ruleset ID

## Recommended Build Method

Do not hand-build the whole domain from scratch every time.

Use this process instead:

1. Export a working domain schema XML from Jaspersoft.
2. Keep Jasper's existing structure intact.
3. Edit only the relevant `jdbcTable id="JoinTree_*"` sections and supporting table resources.
4. Re-import the full schema XML.

This is more reliable than trying to import a fragment or recreate presentation metadata by hand.

## What Caused the Duplicate Name Errors

The duplicate-name import failures came from the presentation layer, not the SQL join logic.

What to avoid:

- manually creating extra presentation `itemGroups` for duplicated table aliases
- manually adding duplicate presentation elements with the same labels
- keeping experimental join trees that are only useful for testing alias behavior

What worked:

- let Jasper manage the presentation layer
- keep only the needed join trees
- edit the `resources` section carefully

## Recommended XML Strategy for an LLM

When an LLM is asked to build or repair the domain XML, it should follow these rules:

1. Start from a real exported schema XML from the target Jasper environment.
2. Preserve:
   - `<schema>`
   - datasource definitions
   - existing table resource definitions
   - Jasper-generated structure and aliases
3. Reuse only:
   - `JoinTree_1`
   - `JoinTree_2`
4. Remove or ignore experimental join trees such as:
   - `JoinTree_5`
   - `JoinTree_7`
   - any temporary alias-test trees
5. Do not invent extra presentation metadata unless the export already uses it that way.
6. Prefer editing the `jdbcTable id="JoinTree_2"` resource over rebuilding the entire schema.

## Tables Needed in the Domain

### Required for JoinTree_2

- `CFR_TMX_RULESETAUD`
- `TBL_TMX_AUDIENCE` as alias `TBL_TMX_AUDIENCE_1`
- `CFR_TMX_RULESETRULE`
- `TBL_TMX_RULE`
- `CFR_USERLOGIN`
- `PERSON` as alias `PERSON_1`
- `PERSONOPTIONAL1`

### Optional

Only add these if needed for deeper analysis:

- `CFR_TMX_RULEDATA`
- `TBL_TMX_RULEDEF_CRITERIA`
- `TBL_TMX_DATASETUSERS`

Note:

- `TBL_TMX_DATASETUSERS` can explode row counts and make the audit harder to read.
- Leave it out of the first audit version unless audience membership proof is required.

## Presentation Layer Guidance

For ad hoc reporting, expose these groups under `JoinTree_2`:

- `CFR_TMX_RULESETAUD`
- `CFR_TMX_RULESETRULE`
- `TBL_TMX_AUDIENCE_1`
- `TBL_TMX_RULE`
- `CFR_USERLOGIN`
- `PERSON_1`
- `PERSONOPTIONAL1`

If `CFR_USERLOGIN`, `PERSON_1`, or `PERSONOPTIONAL1` are missing from the visible Sets and Items panel, the actor lookup will not be usable in ad hoc even if the underlying joins exist.

## Recommended Ad Hoc Fields

For the first report, select:

- `TBL_TMX_AUDIENCE_1.Aud_PK`
- `TBL_TMX_AUDIENCE_1.Aud_Name`
- `CFR_TMX_RULESETAUD.LOGACTIONBY`
- `CFR_TMX_RULESETAUD.LOGACTIONTM`
- `CFR_TMX_RULESETAUD.TxnID`
- `CFR_TMX_RULESETRULE.RuleSetRule_RuleFK`
- `PERSON_1.PersonNumber`
- `PERSON_1.FullName`
- `PERSONOPTIONAL1.Text13`

Optional:

- `TBL_TMX_RULE.Rule_PK`

## Recommended Filters

Use one or both:

- `TBL_TMX_AUDIENCE_1.Aud_PK = 47188`
- `TBL_TMX_AUDIENCE_1.Aud_Name = 'CRU- Processing Lab Tier 2'`

Sort:

- `CFR_TMX_RULESETAUD.LOGACTIONTM` descending

## SQL Pattern Confirmed in AR

This is the working query pattern produced by Advanced Reporting:

```sql
select top 1000
  "CFR_TMX_RULESETAUD"."LOGACTIONBY" as "CFR_TMX_RULESETAUD_LOGACTIONBY",
  "CFR_TMX_RULESETAUD"."LOGACTIONTM" as "CFR_TMX_RULESETAUD_LOGACTIONTM",
  "CFR_TMX_RULESETAUD"."TxnID" as "CFR_TMX_RULESETAUD_TxnID",
  "CFR_TMX_RULESETRULE"."RuleSetRule_RuleFK" as "CFR_TMX_RULESETRULE_RuleSetRule_RuleFK",
  "PERSONOPTIONAL1"."Text13" as "PERSONOPTIONAL1_Text13",
  "PERSON_1"."FullName" as "PERSON_1_FullName",
  "PERSON_1"."PersonNumber" as "PERSON_1_PersonNumber",
  "TBL_TMX_AUDIENCE_1"."Aud_Name" as "TBL_TMX_AUDIENCE_1_Aud_Name"
from "dbo"."CFR_TMX_RULESETAUD" "CFR_TMX_RULESETAUD"
inner join "dbo"."TBL_TMX_AUDIENCE" "TBL_TMX_AUDIENCE_1"
  on ("CFR_TMX_RULESETAUD"."RuleSetAudience_AudienceFK" = "TBL_TMX_AUDIENCE_1"."Aud_PK")
inner join "dbo"."CFR_TMX_RULESETRULE" "CFR_TMX_RULESETRULE"
  on ("CFR_TMX_RULESETAUD"."RuleSetAudience_RuleSetFK" = "CFR_TMX_RULESETRULE"."RuleSetRule_RuleSetFK")
inner join "dbo"."CFR_USERLOGIN" "CFR_USERLOGIN"
  on ("CFR_TMX_RULESETAUD"."LOGACTIONBY" = "CFR_USERLOGIN"."UserName")
inner join "dbo"."PERSON" "PERSON_1"
  on ("CFR_USERLOGIN"."PersonFK" = "PERSON_1"."PersonPK")
inner join "dbo"."PERSONOPTIONAL1" "PERSONOPTIONAL1"
  on ("PERSON_1"."PersonPK" = "PERSONOPTIONAL1"."PersonFK")
order by "CFR_TMX_RULESETAUD_LOGACTIONTM" desc
```

## Safe Editing Checklist for Future Runs

Before import:

- confirm only the needed join trees remain
- confirm `JoinTree_2` uses `RuleSetRule_RuleSetFK`
- confirm duplicated aliases are intentional, such as `TBL_TMX_AUDIENCE_1` and `PERSON_1`
- confirm actor resolution path includes `CFR_USERLOGIN`
- confirm `PERSONOPTIONAL1` is joined through `PERSON_1.PersonPK`

After import:

- verify `JoinTree_2` appears in the domain
- verify Sets and Items shows all required groups
- verify ad hoc can combine `CFR_TMX_RULESETAUD` with `PERSON_1`
- verify `Text13` is available from `PERSONOPTIONAL1`

## If You Need to Extend the Domain Later

To explain exactly what rule changed, add:

- `CFR_TMX_RULEDATA`
- `TBL_TMX_RULEDEF_CRITERIA`

Then join:

- `TBL_TMX_RULE.Rule_PK = CFR_TMX_RULEDATA.RuleFK`
- `CFR_TMX_RULEDATA.Rule_CriteriaFK = TBL_TMX_RULEDEF_CRITERIA.RuleCriteria_PK`

That extension is useful for:

- identifying the actual criterion value that widened the audience
- determining whether the rule now effectively targets everyone

## Final Recommendation

For future maintenance, keep one known-good exported schema XML under source control and treat it as the canonical template.

Then:

- export
- edit only the join-tree resource sections
- import
- validate with a small ad hoc report

That is much faster and much safer than rebuilding the domain manually in the UI.
