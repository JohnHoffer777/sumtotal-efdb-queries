# checklist.md

## Objective
Use the LMS back-end data to explain what happened in **March 2026** in a way that improves concurrency modeling and separates:
- true user activity
- idle/logged-in time
- repeat LMS usage
- course/player-driven behavior
- noise or very short sessions

Do **not** start with a narrative summary. Work the checklist in order and return outputs for each section before drawing conclusions.

---

## Working rules
- Use **March 1, 2026 00:00:00 through March 31, 2026 23:59:59** as the analysis window unless the underlying system stores timestamps in UTC and a different conversion rule is required.
- Always state:
  - source tables/views used
  - timestamp field used
  - timezone assumptions
  - sessionization logic used
  - any filters/exclusions applied
- Preserve exact counts.
- Prefer **actual session/activity evidence** over inferred web analytics concepts.
- If a requested field does not exist, say **Not found** and propose the closest substitute.
- Keep each pass reproducible: show the SQL used or equivalent extraction logic.

---

## Step 1 - Identify the usable telemetry model
Determine what raw data exists for reconstructing user behavior.

### Questions to answer
- What tables/views contain:
  - authentication/login events
  - session records
  - page/activity events
  - course launch events
  - course completion events
  - heartbeat/ping/activity tracking events
  - logout events
  - token/session timeout data
  - user profile metadata
- What are the primary keys and join keys?
- Is there an explicit `session_id` or equivalent?
- What timestamp fields exist and what timezone are they stored in?

### Deliverable
Return a table with these columns:

| domain | table_or_view | useful_fields | join_keys | timestamp_field | notes |
|---|---|---|---|---|---|

---

## Step 2 - Confirm sessionization rules
Determine how the LMS defines or can reconstruct a session.

### Deliverable
Return:
1. A plain-language description of the session model
2. The exact logic you will use for session reconstruction
3. Any ambiguities that could bias concurrency estimates

---

## Step 3 - Build the March 2026 session extract
Construct the session-level dataset for March 2026.

### Required fields
- user_id
- session_id (or synthetic session key)
- session_start_ts
- session_end_ts
- total_event_count

### Deliverable
Provide:
- row count
- distinct users
- distinct sessions
- SQL used

---

## Step 4 - Quantify real session duration
### Metrics
- mean, median, p75, p90, p95, max

---

## Step 5 - Separate active vs idle
Identify idle gaps >5, >10, >15 minutes.

---

## Step 6 - Compute concurrency
- 1-min or 5-min intervals
- peak, p95, average

---

## Step 7 - Time-of-day distribution
Sessions and activity by hour and weekday.

---

## Step 8 - New vs returning users
Distribution and recency.

---

## Step 9 - Filter noise sessions
Compare:
- no filter
- <10s removed
- single-event removed
- both removed

---

## Step 10 - Learning behavior
Identify course-related sessions.

---

## Step 11 - Multi-session behavior
Detect overlapping sessions per user.

---

## Step 12 - Auth/session policy
Understand timeout + refresh behavior.

---

## Step 13 - Interpretation
Explain what happened in March.

---

## Step 14 - Final outputs
Provide JSON summary + capacity assumptions.
