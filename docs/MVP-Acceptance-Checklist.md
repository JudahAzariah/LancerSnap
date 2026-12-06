# MVP acceptance checklist (LS-25)

Validation date: 2026-11-29 (automated) and 2026-11-30 (live run), on `main`
after LS-24 and LS-26. Covers SDD v0.2 user
stories US-01 to US-13, constraints RC-01 to RC-12, DD-08 to DD-10, and the
MVP scope boundaries (SDD §2.4).

## How this was tested

There is no staging environment: the project has one Supabase project. The
project owner chose (2026-11-29):

1. **Automated end-to-end tests** (`backend/tests/test_e2e_flows.py`, 9
   journeys). Each one drives a complete flow through:
   - the real backend, using the same HTTP endpoints the app calls;
   - the real migrations, on a throwaway Postgres;
   - the real background steps: the AI worker, routing, duplicate detection,
     and notification delivery.

   Only the outside services are stand-ins: a scripted mock AI and fake photo
   storage. They are free and repeatable, and they run with the rest of the
   suite.
2. **One guided live run** by the owner in the browser, against the real
   Supabase project, with one real Claude Haiku analysis (see "Live run"
   below).

The app's screens are covered by their own tests (`mobile/src/__tests__`).
Browser-automated tests were not added: they would need a test-only sign-in
path, which risks becoming a backdoor.

Totals on this branch:

| Suite | Tests | Result |
| :--- | :--- | :--- |
| Backend | 463 | all pass |
| App | 208 | all pass |
| Database | 66 | all pass |
| **Total** | **737** | **all pass** |

## User stories (US-01 to US-13)

Criteria are as stated in the SDD and quoted in the roadmap issues.

| Story | Acceptance check | Automated evidence | Result |
| :--- | :--- | :--- | :--- |
| US-01 Submit Report | A student submits a photo, a location, and an optional note, and gets a unique reference and receipt; a valid report is stored even if AI is down. | `test_e2e_flows.py` lifecycle, AI-off and AI-failure journeys; `test_reports.py`; `snap-and-report`, `review-step`, `report-submitted` app tests | **Pass** |
| US-02 AI Classify Report | AI suggests a supported category, and the interface labels it as an AI suggestion. | lifecycle journey (category `source: ai_suggestion`); `test_classification.py`; `report-details` app tests | **Pass** |
| US-03 Track Report | Students see only their own reports and the latest authorized status. | lifecycle and "two students" journeys; `test_report_tracking.py`; `test_security_matrix.py` | **Pass** |
| US-04 Receive Resolution Update | The configured student-facing update is generated on resolution. | lifecycle journey (in-app notification with the resolution note); `test_notifications.py` | **Pass** |
| US-05 Reopen Report | A permitted student reopen changes the state, records the event, and returns the report to the authorized queue. | lifecycle journey (reopen, then back in the team queue as Reopened); `test_resolve_reopen.py` | **Pass** |
| US-06 Report Location | A supported campus location is attached to the report and shown to authorized staff. | all journeys; `test_reference.py`; `location-step` and `no-device-location` app tests | **Pass** |
| US-07 View Assigned Reports | Staff see only reports in their authorized team scope. | lifecycle and "two teams" journeys; `test_staff_queue.py`; `test_security_matrix.py`; `test_admin_users_flow.py` (LS-26); live run | **Pass** |
| US-08 Review AI Information | AI information (category, details, priority, possible duplicates) is visible to authorized staff and kept apart from staff decisions. | lifecycle and duplicate journeys; `test_category_correction.py`; `ai-analysis-panel` and `staff-report-details` app tests | **Pass** |
| US-09 Update Report Status | Allowed transitions are saved by the backend, attributed to an authorized actor, and shown in the student view. | lifecycle journey (full history as the student sees it); `test_workflow.py` (every from/to pair); live run (assignment needed the LS-26 fix) | **Pass** |
| US-10 Resolve Report | Authorized staff resolve with resolution information, and the student sees the result. | lifecycle journey; `test_resolve_reopen.py` (a note is required) | **Pass** |
| US-11 Manage Routing | An admin saves a routing rule and the engine applies the active rule to matching reports. | "admin routing changes" journey (rule moved to another team; new reports follow); `test_routing.py`; `admin-routing` app tests | **Pass** |
| US-12 View Report Trends | Reports can be grouped by category, location, status, or time period. | lifecycle journey (trends after close); `test_analytics.py` (exact counts and times); `admin-analytics` app tests | **Pass** |
| US-13 Manage Categories | Admins create, update, or deactivate categories. | "admin routing changes" journey (deactivated category no longer offered or routed); `test_reference.py` | **Pass** |

## Failure handling (DD-08, RC-10, RC-02, RC-03)

| Situation | Expected | Evidence | Result |
| :--- | :--- | :--- | :--- |
| AI fails on every attempt | Report kept and visible; goes to manual review (`ai_failed`); a reviewer routes it | "ai-fails" journey | **Pass** |
| AI unsure | Manual review (`uncertain`) | "ai-uncertain" journey | **Pass** |
| No routing rule for the category | Manual review (`no_matching_rule`) | "no routing rule" journey | **Pass** |
| AI turned off | Report accepted; manual review (`ai_unavailable`) | "AI turned off" journey | **Pass** |
| Failed analysis retried | Retry succeeds and routes the report itself | "retried" journey | **Pass** |
| Notification delivery fails | Status is unchanged and still visible; failure recorded | `test_notifications.py` | **Pass** |
| Photo storage unavailable | Submission refused clearly; nothing half-saved | `test_reports.py`, `test_media.py` | **Pass** |

## Requirement constraints (RC-01 to RC-12)

| Constraint | Evidence | Result |
| :--- | :--- | :--- |
| RC-01 Access control | `test_security_matrix.py` (all 44 endpoints); audit §1 | **Pass** |
| RC-02 AI uncertainty | uncertain → manual review; "Uncertain result" shown to staff | **Pass** |
| RC-03 Human oversight | People route, assign, change status, resolve; AI never changes status | **Pass** |
| RC-04 Configurable routing | Admin rule change takes effect without code changes (journey) | **Pass** |
| RC-05 Team-based routing | Routing targets teams; people accept or assign within a team | **Pass** |
| RC-06 Duplicate handling | Flagged as a suggestion; never merged or closed (journey) | **Pass** |
| RC-07 Safety priority | Hazards are always high priority and sorted first in the queue (`test_priority_uncertainty.py`, `test_staff_queue.py`) | **Pass** |
| RC-08 Emergency boundary | Notice on four student screens; AI hazard text points to 911 | **Pass** |
| RC-09 Secure media | Private bucket, signed short-lived links (audit §2, live) | **Pass** |
| RC-10 Error handling | See "Failure handling" | **Pass** |
| RC-11 Accessibility | Audit §4; three web defects fixed in LS-24 | **Pass** |
| RC-12 Status transparency | History and notes shown to the student; who and which team are never shown | **Pass** |

## MVP scope boundaries (SDD §2.4, DD-10)

Checked in the code, dependencies, and app configuration on 2026-11-29.

| Out of scope | Finding | Result |
| :--- | :--- | :--- |
| Harassment or disciplinary reporting | No such categories, screens, or endpoints | **Preserved** |
| Facial recognition or identifying people | No such code or library; the AI prompt forbids describing or identifying anyone | **Preserved** |
| Continuous GPS or device location | No location library or permission (guarded by the `no-device-location` test); location is a chosen campus place | **Preserved** |
| Emergency dispatch | Nothing contacts emergency services; the notice says so | **Preserved** |
| Automated consequential decisions | AI output is advisory; every status change is a person's action (`test_workflow.py`) | **Preserved** |
| Replacing CBU work-order systems | Standalone dashboard; no integration | **Preserved** |

## Live run (owner, browser, real Supabase, one real AI call)

This is also the end-to-end demonstration script. The owner ran it in the
browser on 2026-11-30 against the real Supabase project, using the student,
staff, and administrator test accounts. Each result was confirmed read-only
in the database afterwards (status history with the actor's role,
notification delivery, and assignment history).

| # | Step | Expected | Result |
| :--- | :--- | :--- | :--- |
| 1 | Student: Snap & Report → photo → location → note → Submit | "Report received" with a reference code | **Pass**: RPT-000009 |
| 2 | Student: My reports → open it, refresh | Status moves on from Submitted | **Pass**: the real AI finished in 2 s and the system moved it to Assigned |
| 3 | Admin: open the same report | Real AI analysis shown as a suggestion | **Pass**: Claude Haiku 5.5, marked uncertain (60%), so it went to manual review as designed (RC-02) |
| 4a | Admin: route it from Manual review | Report sent to a team | **Pass**: routed to IT / Technology Support |
| 4b | Assign to a team member / Accept | Staff member becomes the handler | **Failed at first, then fixed**: no staff were on any team and the app had no screen to add them. Filed as #69 and fixed in LS-26 (#70). After the fix, RPT-000001 was assigned to the staff account (3 assignment changes recorded). |
| 4c | Start work → resolve with a resolution note | Saved; student notified | **Pass**: RPT-000009 (by admin) and RPT-000001 (by staff); notifications delivered |
| 5 | Student: Notifications, then the report | Resolution note shown; "How it was resolved" shown | **Pass**: the student opened the "Resolved" notification for RPT-000001 |
| 6 | Student: Reopen with a reason | Status Reopened; reason in the history | **Pass**: RPT-000001 reopened by the student with a reason. (RPT-000009 could not be reopened because it had been Closed, which is correct: Closed is final.) |
| 7 | Admin: Staff queue, then Report trends | Reopened shown; trends count it | **Pass**: RPT-000001 shows Reopened; trends show 9 reports, 2 reopened, 4 resolved at least once |

### Found in the live run

- **Defect, fixed:** there was no administrator screen for user roles and team
  membership. As a result, nobody could be assigned a report. It is now fixed
  in LS-26 (#69, #70): a "Users & teams" screen, and staff Home names their
  teams. Automated tests could not catch this, because they set up team
  members directly; only using the app did.
- **Expected, kept:** the student gets "sent to a campus team" seconds after
  submitting, because routing is automatic and fast. RC-12 asks for status
  changes to be shown, so it stays.
- **Expected, kept:** a Closed report cannot be reopened (owner decision,
  LS-20).

## Observations (not failures)

1. **Stored photos kept the original file's metadata: fixed in LS-31
   (2026-12-05).**
   - A read-only check found the camera's GPS position, date, and device in
     10 of 11 stored photos. All 10 were web uploads of the original file.
   - The fix works in two places:
     - **The app** redraws every photo as a new JPEG before upload, so the
       original never leaves the device and HEIC becomes JPEG.
     - **The backend** re-encodes each photo again at submission, replaces
       the stored file, checks the result, and refuses a photo it cannot
       clean.
   - The 11 existing photos were cleaned with
     `scripts/strip_stored_photo_metadata.py` and verified. All 12 stored
     photos now have no metadata.
   - Live check: a library photo submitted from an iPhone (RPT-000012) was
     stored with no EXIF or GPS.
2. **Teams and routing rules are unverified examples** (OQ-01). Real CBU
   ownership must be confirmed before production.
3. **Phone testing (LS-28, 2026-12-01).** The owner ran the app on an iPhone
   through Expo Go over tunnels (campus Wi-Fi blocks devices from reaching
   each other; see `Development-Setup.md`). Everything worked:
   - sign-in;
   - Snap & Report with the real camera and the photo library;
   - My reports, notifications, and reopen;
   - the staff queue and report details, including the photo;
   - the admin screens.

   Still not validated:
   - Android;
   - push notifications (the app uses in-app notifications);
   - VoiceOver and TalkBack on a device. VoiceOver was not tested in LS-28;
     screen-reader behaviour is covered only by the automated accessibility
     tests and the web check in LS-24.
4. **No staging environment or deployment.** The app runs locally against the
   one Supabase project; deployment is outside this roadmap.
