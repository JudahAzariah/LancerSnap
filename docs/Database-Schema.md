# LancerSnap — Database Schema

The PostgreSQL schema for LancerSnap, as created by the migrations in
`supabase/migrations/`. It implements the conceptual data areas in SDD v0.2
§5.6. The migration files are the source of truth; this page explains them.

## Tables

| SDD data area | Table | What a row is |
| :--- | :--- | :--- |
| Users and roles | `profiles` | One per signed-in user: their application role. Identity itself lives in Supabase `auth.users`. |
| Users and roles | `teams` | An operational team / role-based queue that can receive reports. |
| Users and roles | `team_members` | A staff member's membership in a team; defines which reports they may see. |
| Locations | `locations` | A supported campus building or location, with a type and an active flag. |
| Categories | `categories` | An administrator-managed report category. |
| Routing rules | `routing_rules` | "Reports of this category (optionally at this location) go to this team." |
| Reports | `reports` | A submitted campus issue report. |
| Report media | `report_media` | A reference to a photograph held in private object storage. |
| AI analysis | `ai_analyses` | One AI analysis attempt for a report. Advisory only. Since LS-30 it also stores the observed evidence (`visible_evidence`, `photo_quality`, `note_agreement`) apart from the AI-written summary. |
| AI analysis | `ai_decisions` | One bounded decision (LS-30) on an analysis: the chosen option, raw probabilities, provider request id, and the policy outcome (`auto_route` or `manual_review` with a reason). Backend only; never generated prose. See [Bounded-Decisions.md](Bounded-Decisions.md). |
| Duplicate candidates | `duplicate_candidates` | A suggestion that two reports may describe the same issue. |
| Status history | `status_history` | One status change: from, to, who, when, optional note. |
| Status history | `assignment_history` | One team or assignee change: from, to, who, when, optional staff-only note (LS-20). |
| Notifications | `notifications` | One notification for a student about one status change, with its channel, delivery state, and when they read it (LS-21). |

## Relationships

```mermaid
erDiagram
    profiles ||--o{ team_members : "belongs to"
    teams ||--o{ team_members : has
    categories ||--o{ routing_rules : "routed by"
    locations |o--o{ routing_rules : "optionally narrows"
    teams ||--o{ routing_rules : receives
    profiles ||--o{ reports : submits
    locations ||--o{ reports : "occurred at"
    categories |o--o{ reports : "classified as"
    teams |o--o{ reports : "assigned to"
    reports ||--o{ report_media : has
    reports ||--o{ ai_analyses : "analyzed by"
    ai_analyses ||--o{ ai_decisions : "checked by"
    reports ||--o{ duplicate_candidates : "may duplicate"
    reports ||--o{ status_history : records
    reports ||--o{ assignment_history : "handled by"
    reports ||--o{ notifications : triggers
```

## Design rules built into the schema

- **Roles** are `student`, `staff`, `administrator`. Every new user gets a
  `student` profile automatically; elevated roles are assigned deliberately.
- **Report statuses** are exactly the SDD §6.4 set: `submitted`, `assigned`,
  `in_progress`, `resolved`, `reopened`, `closed`. The schema restricts the
  *values*; which *transitions* are allowed is enforced by the backend (LS-20).
- **Routing targets teams, never individuals** (RC-05, DD-05). `routing_rules`
  has a `team_id` and no user column. A rule with no location applies to every
  location; a rule with a location is more specific. At most one active rule
  exists per category, and per category + location.
- **Category: suggested vs. confirmed** (US-08). `reports.category_id` is the
  category currently used for routing and display. It is staff-confirmed only
  when `category_confirmed_by` is set. The AI's own suggestion is kept
  separately in `ai_analyses.suggested_category_id`.
- **AI output is advisory** (RC-02, RC-03). `ai_analyses` stores the
  suggestion, confidence, and an explicit `is_uncertain` flag. Each retry is a
  new row; the newest row is the current result. Nothing in the schema lets an
  AI row change a report's status. A row starts `pending` (queued with the
  report), then becomes `succeeded` or `failed`; a failure keeps a short reason
  in `error_message` (for example `timeout`) and no result (LS-11). The fields
  of a result and how they are validated are described in
  [AI-Analysis-Schema.md](AI-Analysis-Schema.md) (LS-12).
- **Duplicate suggestions are non-destructive** (RC-06). A
  `duplicate_candidates` row only links two reports and records the staff
  disposition (`pending`, `confirmed_duplicate`, `not_duplicate`). How
  candidates are found is described below (LS-15).
- **Photos are references, not public files** (RC-09). `report_media` stores
  the storage bucket and object path; the file is in private storage (LS-08).
- **Status history is the audit trail** (RC-12). `actor_id` is null when the
  system made the change.
- **Notifications are a side effect.** A failed delivery is recorded in
  `notifications`; it never changes `reports.status`.
- **Report reference codes** (`RPT-000001`, …) are generated by the database
  and are unique.

## Reference data: locations and categories

`20261116020000_locations_and_categories.sql` seeds the two lists the reporting
flow needs. Both are configuration data, managed by administrators through the
backend (`/admin/locations`, `/admin/categories`) with no schema or app change.

- **Locations** — 20 campus locations supplied by the project owner. Each has a
  `name`, a `location_type`, and `is_active`. `location_type` is free text in
  lower-case identifier form (`building`, `residential`, `outdoor_area`,
  `parking` so far), so a new kind of location is just a new value. More
  specific places (a floor, a room, a named lot) can be added as further rows.
- **Categories** — the six candidate categories from SDD §2.3, each with a
  short description of the kind of issue. Descriptions never name a
  responsible office; who handles a category is routing configuration.
- **Nothing is ever deleted.** A location or category that is no longer
  offered is deactivated: it disappears from the lists used for new reports
  but stays on historical reports.

## Report photo storage

`20261116030000_report_media_bucket.sql` creates the private Supabase Storage
bucket `report-media` (RC-09).

- **Private, with no storage policies.** Nobody can list, read, upload, or
  delete files in it with a user token or the publishable key.
- **All access goes through the backend**, which checks permissions and then
  issues a short-lived signed URL for exactly one file:
  - *Upload* (`POST /media/uploads`, students only): the backend validates the
    declared type and size, chooses the path (`<uploader id>/<random>.<ext>`),
    and records a `report_media` row not yet attached to a report.
  - *View* (`GET /media/{id}/url`): only the uploader for an unattached photo;
    otherwise anyone who may view the report — its submitter, staff on the
    report's assigned team, or an administrator. The link is valid for 5 minutes.
- **Limits:** JPEG, PNG, WebP, HEIC/HEIF; 10 MB. Enforced by the backend and
  again by the bucket itself.
- A missing photo and a photo you may not see return the same "not found".
- Storage failures return an error to the caller and record nothing (RC-10).

## Duplicate detection (LS-15)

`backend/app/duplicates.py` records possible duplicates in
`duplicate_candidates`. It follows the first stage of OQ-04: category,
location, submission time, and text. Image similarity is not used (deferred by
OQ-04), and no other technology is involved.

Two reports are paired when they are at the **same location**, were submitted
within **`DUPLICATE_WINDOW_HOURS`** (default 72) of each other, and either:

- both have a category and it is the **same** one; or
- at least one has no category yet, and their **text** (note plus AI summary)
  overlaps by at least **`DUPLICATE_TEXT_THRESHOLD`** (default 0.3, word
  overlap from 0 to 1).

Reports with different categories are never paired. A report's category here
is the staff-confirmed one, otherwise its newest validated AI suggestion. The
window and threshold are implementation choices, not SDD values; OQ-04 itself
remains open for later stages such as image similarity.

- **When it runs:** after each AI analysis finishes (succeeded or failed), or
  at submission when AI analysis is turned off. It runs in its own savepoint:
  if it fails, the report and its analysis are unaffected.
- **What it stores:** one row per pair (never both directions), with
  `similarity_signals`: `rule`, `same_location`, `same_category`,
  `hours_apart`, `text_similarity`. At most 10 new candidates per run. Running
  it again never duplicates a pair or undoes a staff decision.
- **What it never does:** change, merge, close, or delete a report.
- **Who sees candidates:** staff who handle the report (its team) and
  administrators, through `GET /reports/{id}/duplicates`, and only candidates
  whose other report they can also handle. Students cannot see them.
- **Staff decisions:** `PATCH /reports/{id}/duplicates/{candidate_id}` with
  `not_duplicate` (keep both reports separate), `confirmed_duplicate`, or
  `pending`. It records who decided and when. Confirming is only a record:
  nothing is merged or closed.

## Access control

Access follows SDD RC-01 and is enforced in two layers.

**1. The backend (authoritative).** The FastAPI backend connects with a
server-side connection string and is the only writer. It looks up the caller's
role and team membership on every request (`backend/app/authz.py`) and scopes
every query accordingly.

**2. Row-level security (second layer).** For anything that reaches Supabase
directly with a user's token, the policies in
`20261116010000_access_policies.sql` allow **read-only** access:

| Table | Student | Staff | Administrator |
| :--- | :--- | :--- | :--- |
| `reports` | own reports | reports assigned to a team they belong to | all |
| `report_media`, `ai_analyses`, `status_history` | for reports they can see | for reports they can see | all |
| `duplicate_candidates` | none | for reports assigned to their team | all |
| `assignment_history`, `ai_decisions` | none | none (read through the backend) | none (read through the backend) |
| `notifications` | own | own | all |
| `profiles` | own | own | all |
| `teams`, `team_members` | none / own rows | own team / own rows | all |
| `locations`, `categories` | active rows | active rows | all |
| `routing_rules` | none | none | all |

- Signed-out callers (`anon`) have no access to any table.
- No role can insert, update, or delete through the public API, including
  administrators. All writes go through the backend.
- A user counts as staff for a team only while their role is `staff` **and**
  they have a membership row; removing the staff role removes the scope.
- The staff queue (`GET /staff/queue`, LS-18) applies the same rule: staff see
  reports assigned to their teams, administrators see every report, students
  get 403. It can be filtered by status, priority, and safety hazards, and
  sorted by priority (hazards first), newest, or oldest.
- The policy helper functions live in a non-exposed `private` schema.

### Roles and the first administrator

Every new account starts as `student`. Administrators assign roles and team
membership through the backend (`/admin/users` endpoints). Because only an
administrator can do that, the **first** administrator is set once, by hand,
in the Supabase SQL Editor:

```sql
update public.profiles set role = 'administrator'
where id = (select id from auth.users where email = 'you@example.edu');
```

## Decisions made here and still-open questions

- **Priority values** are `low`, `medium`, `high`. The SDD requires a
  recommended priority but does not name the levels; this is an implementation
  choice that can be changed by a later migration.
- **`closed` is reached from `resolved` by staff** (project-owner decision,
  2026-11-28, for the SDD §6.4 open question). It is final. The full
  transition table is in ARCHITECTURE.md §5.7 and `backend/app/workflow.py`.
- **Teams and routing rules are unverified examples.**
  `20261119000000_example_routing.sql` (LS-16) seeds the five example teams
  named in SDD §1.3, each called "(example, unverified)", and four
  category-wide example rules: Facilities / maintenance → Facilities,
  Housing / residential → Housing / Residential Assistants, Dining or campus
  service-location → Dining, IT / technology → IT / Technology Support.
  "Potential safety hazard" and "Other supported campus issue" have no rule,
  so they go to manual review. None of this is confirmed CBU ownership
  (OQ-01); administrators change it in the app (Routing settings) or through
  `/admin/teams` and `/admin/routing-rules`.

## Routing (LS-16)

`backend/app/routing.py` runs after each AI analysis. A report is routed when
it is still `submitted` with no team, its newest validated analysis is
**confident** (has a category, not uncertain), and an active rule for that
category matches at an active team. A rule for the report's own location wins
over a category-wide rule. Routing sets `assigned_team_id` (a team, never a
person), records the category used (still unconfirmed), moves the report to
`assigned`, and adds a system `status_history` entry with no actor and no
note, so the student sees "Assigned" without being told which team. Reports
that are uncertain, failed, unanalyzed, or match no rule go to manual review
(below). Routing never moves a report that a person has already handled, and
a routing failure never affects the analysis.

## Manual review (LS-17)

`20261119010000_manual_review.sql` adds:

- `teams.is_manual_review`: the one team (at most) that receives reports the
  AI could not route. Seeded as "Manual review (example, unverified)"
  (project-owner decision); administrators move the mark in Routing settings
  or with `PATCH /admin/teams/{id}` `{"is_manual_review": true}`.
- `reports.review_reason`: why a report is in review: `ai_failed`,
  `ai_unavailable` (AI off or never ran), `uncertain`, `no_category`, or
  `no_matching_rule`. Staff-facing; the backend never shows it to students.
  It is cleared when the report leaves review.

A report in review is assigned to the review team (status `assigned`, so the
student sees "Assigned" and nothing about review). If no active review team
is configured, it stays unassigned with its reason, and administrators still
see it. Nothing is lost.

- **Queue:** `GET /review-queue` lists reports in review, with the reason and
  the AI's suggestion, for administrators and staff on the team the report is
  assigned to (the review team). Students get 403.
- **Routing by a person:** `POST /reports/{id}/route` with a category and a
  team. The category becomes staff-confirmed, the review reason is cleared,
  and automatic routing never moves the report again. Reviewers pick teams
  from `GET /teams` (active teams, not the review team).
- **Retry:** a failed analysis can be sent again (`POST /reports/{id}/analysis`).
  While a report sits in review untouched by a person (no one assigned, and
  no staff-confirmed category), a confident retry routes it out of review
  automatically.
- **Manual-review routing** (LS-17) and any further columns will be added by
  later migrations rather than guessed now.

## Staff category correction (LS-19)

No schema change. `PUT /reports/{id}/category` `{"category_id": ...}` sets
`reports.category_id` with `category_confirmed_by` / `category_confirmed_at`,
for administrators and staff on the report's team (others get 404, students
403). The AI's suggestion stays unchanged in `ai_analyses`, so the staff
decision and the AI suggestion are always stored apart. The correction does
not change the report's team or status, and a later AI result never overrides
it. Duplicate decisions use the existing `PATCH /reports/{id}/duplicates/{id}`
(LS-15) and never merge or change reports.

## Assignment and status transitions (LS-20)

Migration `20261128000000_assignment_history.sql` adds `assignment_history`.
Endpoints, for administrators and staff on the report's team (others get 404,
students 403):

- `GET /reports/{id}/workflow`: status, team, assignee, allowed next statuses,
  team members, and the assignment history.
- `POST /reports/{id}/status` `{"status", "note"}`: only the transitions in
  ARCHITECTURE.md §5.7; anything else is 409 and changes nothing. The note is
  stored in `status_history` and **shown to the student**; who made the change
  is not.
- `PUT /reports/{id}/assignee` `{"user_id"}`: accept (yourself), assign to a
  staff member on the report's team, or release (`null`). Recorded in
  `assignment_history` only, never shown to the student.
- `PUT /reports/{id}/team` `{"team_id", "note"}`: send to another active,
  non-review team. The assignee is cleared and the status returns to
  `assigned` (a `status_history` entry, without the staff-only note).

Assignment and team changes are allowed only while the report is `assigned`,
`in_progress`, or `reopened`. A report still in manual review (LS-17) must be
routed from Manual review first (409).

## Student notifications (LS-21)

Migration `20261129000000_in_app_notifications.sql` adds `notifications.read_at`
and allows one notification per status change and recipient. The channel is
in-app (OQ-06 decision). Flow:

1. Every status change goes through `record_status_change`
   (`backend/app/notifications.py`), which also inserts a `pending`
   notification for the submitter in the same transaction, unless the
   submitter made the change.
2. A background worker sets `delivery_state` to `sent`, or to `failed` with
   `failure_reason`, and `attempted_at`. Delivery never updates `reports` or
   `status_history`.
3. The student reads delivered notifications through `GET /notifications/mine`
   and `GET /notifications/unread-count`, and marks them read with
   `POST /notifications/{id}/read` or `POST /notifications/read-all`. Staff
   handling the report see each update's delivery state in
   `GET /reports/{id}/workflow` (`student_updates`).

## Resolution and reopening (LS-22)

No schema change.

- **Resolving:** `POST /reports/{id}/status` with `"resolved"` needs a
  non-empty `note`, which is the resolution note (422 otherwise). It is stored
  in `status_history`, and `GET /reports/{id}` returns the latest one as
  `resolution` while the report is `resolved` or `closed`.
- **Reopening:** `POST /reports/{id}/reopen` `{"reason"}` is only for the
  student who submitted the report. Anyone else gets 404, and staff and admins
  get 403. It works only while the report is `resolved`; otherwise it returns
  409, and a `closed` report is final.
- The reopen is recorded in `status_history` with the student as actor and the
  reason as the note. The report keeps its team and assignee, so it is back in
  that team's queue as `reopened`. `GET /reports/{id}` returns `can_reopen` so
  the app offers the action only when it is allowed.

## Report trends (LS-23)

No schema change. `GET /admin/analytics` is for administrators only; everyone
else gets 403.

**Filters:** `from` and `to` are inclusive UTC days of submission.
`category_id`, `location_id`, and `period` (`day`, `week`, or `month`) are
optional.

**What it counts:** it aggregates `reports` directly, with no stored counters.

- Category is the report's current `category_id`; a report without one counts
  as "No category yet".
- Resolution time is the first `status_history` row to `resolved` minus
  `reports.created_at`.
- `reopened_count` is the number of reports with at least one `reopened` entry.

## Applying migrations

Migrations are plain SQL files, applied in filename order.

**Supabase SQL Editor (simplest):** open the project dashboard → SQL Editor →
paste the contents of each new file in `supabase/migrations/` → Run. Apply each
file once, in order.

**Supabase CLI (optional):** `supabase link --project-ref <ref>` then
`supabase db push`.

To confirm the schema is in place, run this in the SQL Editor. It should return
13 rows, each with `rls_enabled = true`:

```sql
select relname as table_name, relrowsecurity as rls_enabled
from pg_class
where relnamespace = 'public'::regnamespace and relkind = 'r'
order by relname;
```

## Testing migrations

The tests apply every migration to a clean, in-memory PostgreSQL (PGlite) and
check tables, constraints, and the access policies for each role. They never touch a real
Supabase project.

```bash
cd supabase
npm install
npm test
```
