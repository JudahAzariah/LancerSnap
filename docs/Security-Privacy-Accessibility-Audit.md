# Security, privacy, and accessibility audit (LS-24)

Audit date: 2026-11-29, on `main` after LS-23 and the access-token clock fix
(PR #67). Requirements checked: RC-01 (access control), RC-09 (secure media),
RC-11 (accessibility), RC-08 (emergency boundary), SDD §5.7 and §6.5,
RISK-07 (unauthorized data access).

## Summary

| Area | Result |
| :--- | :--- |
| Sign-in required on every protected endpoint | Pass (43 of 44 endpoints; `/health` is public by design) |
| Role checks (student / staff / administrator) | Pass |
| Students cannot see other students' reports | Pass |
| Staff cannot see other teams' queues or reports | Pass |
| Protected photos cannot be opened without authorization | Pass (tests and live Supabase check) |
| No secrets in the repository, its history, or the app bundle | Pass |
| Colour contrast, control labels, text size, non-colour indicators | Pass (automated) |
| Screen-reader view of core screens (web build) | Pass after fixes (3 defects found and fixed in this audit, see §4) |
| Emergency-boundary message | Pass |
| Screen-reader check on a phone | **Not done** (phone testing is deferred) |

Security, privacy, and secret handling: no defects. Accessibility: three
defects in the web build's screen-reader output (§4, "Defects found"). The
owner chose to fix them in this audit rather than file follow-up issues; all
three are fixed and re-checked. Observations are listed at the end.

## How to repeat the audit

```bash
cd backend && .venv/Scripts/python -m pytest tests/test_security_matrix.py tests/test_secret_scan.py
cd mobile && npx jest src/__tests__/accessibility-audit.test.tsx
cd mobile && npx expo export --platform web --output-dir ../build-web
python scripts/secret_scan.py --bundle build-web
```

(Do not commit `build-web/`.)

## 1. Access control (RC-01, RISK-07)

`backend/tests/test_security_matrix.py` checks the application as a whole:

- **Inventory.** All 44 endpoints the backend serves are listed with who may
  call them (public, signed-in, student, staff, administrator). The test fails
  if an endpoint is added without an entry, so no endpoint can ship without an
  access decision.
- **Sign-in.** Every endpoint except `/health` returns 401 without a token.
- **Roles.** Each role is refused (403) by every endpoint meant for another
  role. A valid token for someone with no LancerSnap profile is refused
  everywhere.
- **Records.** One report with a photo, checked against six kinds of user:
  - its student, another student;
  - staff on its team, staff on another team, staff on no team;
  - an administrator.

  Each one gets exactly the access the rules allow. Outsiders get 404 for
  report details, photos, AI analysis, duplicates, and the workflow view, so
  report ids cannot be probed (an unknown id and a forbidden one get the same
  answer).
- **No side effects.** Status, assignee, team, category, routing, and reopen
  requests from outsiders are all refused, and the report and its history are
  unchanged afterwards.
- **Queues.** Staff see only their own team's queue; staff on no team see
  nothing. Students' "My reports" lists only their own reports.

The per-feature test files (LS-04 to LS-23) test each endpoint in more depth.
Result: **60 checks, all passing.**

## 2. Protected media (RC-09)

- **Tests:** photos are only reachable through short-lived signed links
  (at most 10 minutes), issued only to people who may see the report (see
  above and `test_media.py`).
- **Live check against the real Supabase project** (read-only, status codes
  only; no file contents were downloaded or printed):
  - The `report-media` bucket is not public.
  - A real report photo requested through the public URL, with no sign-in:
    **400** (refused).
  - The same photo requested directly, with no sign-in: **400** (refused).
  - Using only the app's public (publishable) key: download **400**
    (refused); listing the bucket returns **0 objects** (row-level security
    hides every file).

Result: **pass.**

### Photo metadata (LS-31, 2026-12-05)

A camera photo can carry where it was taken (GPS), when, and on which device.
LancerSnap needs none of that: the location is the campus place the student
picks.

- **App:** every taken or chosen photo is redrawn as a new JPEG before
  upload (`mobile/src/report/cleanPhoto.ts`). Its metadata and the original
  file never leave the device. Photos larger than 2048 px on their longest
  side are scaled down.
- **Backend (the authority):** at submission, `backend/app/photo_privacy.py`
  does the following:
  - re-encodes the stored photo from its pixels, applying the camera's
    orientation first and keeping the colour profile;
  - replaces the uploaded file;
  - checks that no EXIF, XMP, or comment data remains.

  If the photo cannot be decoded, the report is refused rather than stored
  with its metadata. HEIC/HEIF uploads are no longer accepted.
- **Existing photos:** a read-only check found GPS in 10 of 11 stored photos.
  All 11 were cleaned with `scripts/strip_stored_photo_metadata.py` (dry run
  by default; `--apply` overwrites and re-checks each one). A second check
  found 0 of 12 with metadata.
- **Tests:** `backend/tests/test_photo_privacy.py` and
  `mobile/src/__tests__/clean-photo.test.ts`.
- **Live:** an iPhone library photo (RPT-000012) was stored with 0 EXIF tags
  and no GPS.

Result: **pass.**

## 3. Secrets (SDD §5.7)

`scripts/secret_scan.py` searches for:

- Anthropic keys, Supabase secret keys, and service-role tokens;
- database URLs with a password, JWT secrets;
- private keys and AWS keys;
- tracked `.env` files.

It searches every tracked file, every line ever added in the git history, and
(with `--bundle`) a built app. It prints only where a finding is, never the
value. `backend/tests/test_secret_scan.py` proves that it finds each kind,
using fake secrets assembled at run time.

| Scanned | Result |
| :--- | :--- |
| Tracked files | Clean |
| Whole git history (all commits) | Clean |
| `.env` files | Not tracked (`.gitignore`) |
| Built web app (`expo export`) | Clean |

As a second check, the backend's real database URL, Anthropic key, and
Supabase secret key were compared against the built app's files: none of the
three is present. The app contains only what it must: the Supabase URL, the
publishable key (which allows only what row-level security allows), and the
backend address.

Result: **pass.**

## 4. Accessibility (RC-11, SDD §6.5)

### Automated (`mobile/src/__tests__/accessibility-audit.test.tsx`)

- **Contrast (WCAG 2.x AA).** Every text colour pair used is at least
  4.5:1, and borders and focus/selection indicators are at least 3:1. Text
  pairs checked:
  - normal and muted text on the background and surface colours;
  - button labels, links, and secondary buttons;
  - error text and the warning box.
- **Labels.**
  - Every text input has an accessibility label.
  - Every pressable element has a role and a label.
  - Buttons are drawn by the shared `Button` component, which always sets
    both.
- **Readable text.** No text is smaller than 13 points; body text is 15–16.
- **Not by colour alone.** Statuses are written as words. "New",
  "Delivered", "Not delivered", the duplicate decisions, and safety hazards
  use words or symbols as well as colour (also checked in each feature's
  tests).

### Browser accessibility tree (what a screen reader reads)

- **Sign-in screen:** a heading, labelled "Email" and "Password" fields, and a
  "Sign in" button. Pass.
- **Signed-in screens:** see "Manual review" below.

### Manual review (browser accessibility tree, web build, 2026-11-29)

The owner signed in, first as the test student and then as the administrator.
Each screen's accessibility tree, which is what a screen reader reads, was
inspected without submitting or changing anything.

| Screen | What a screen reader gets | Result |
| :--- | :--- | :--- |
| Home (student) | Heading, named buttons, emergency notice as an alert | Pass |
| Snap & Report | Heading, alert, named photo buttons, labelled note field with a character count; "Continue" announced as disabled until a photo is added | Pass, except D2 |
| My reports | Each report is one button: number, location, date, status in words | Pass |
| Report details (student) | Back link, headings in order, photo description, resolution box, Closed explanation, history | Pass |
| Notifications | Each notification is one button: report, new status, explanation, staff note | Pass |
| Staff queue | Filter groups as radio groups; each report reads status, hazard, priority, category in words | Pass, except D1 |
| Staff report details | Headings for each panel; AI warnings use symbols and words (⚠, ▲, ?); live region present | Pass |

Screens left behind in the navigation stack are hidden from screen readers
(`display: none` and `inert`). The back arrow's icon has no name of its own,
but it sits inside the named back link. Both are correct.

### Defects found (all fixed in this audit)

- **D1. Selected option is not announced on the web (moderate).**
  - `ChoiceList` and the location list mark the selected option with
    `accessibilityState={{ checked }}`. React Native Web 0.21 does not turn
    that into `aria-checked`. A screen reader hears "Priority, radio" with no
    indication of whether it is selected. The visible "●" is not read either,
    because the label replaces the text.
  - Affects every picker on the web: queue filters, category, team, routing,
    analytics, and the student's location step.
  - Native iOS and Android do read `accessibilityState`.
- **D2. Back button reads "index, back" (minor).** The Home screen has no
  title, so the back button on Snap & Report uses the route's internal name.
- **D3. Busy state is not announced on the web (minor).** `Button` passes
  `busy` only through `accessibilityState`, so there is no `aria-busy`. In
  practice the label changes to "Saving…" or "Sending…", so the state is
  still communicated in words. The disabled state is announced correctly,
  because `disabled` is also passed.

### Fixes and re-check

- **D1:** `aria-checked` is set as well as `accessibilityState` in
  `ChoiceList` and the location list.
  - Re-checked in the browser: every radio on the staff queue reports `true`
    or `false`, and the value moves when the selection changes.
  - A test now fails if a pressable sets a checked state without
    `aria-checked`.
- **D2:** the Home screen has the title "Home". Re-checked: the back button
  reads "Home, back". A test now requires a title on every screen.
- **D3:** `Button` also sets `aria-busy` and `aria-disabled`. Checked in the
  source by a test.

The native test renderer folds `aria-*` props into `accessibilityState`, so
the D1 and D3 web output can only be seen in a browser. That is why D1 was
re-checked there.

## 5. Emergency boundary (RC-08)

"Not for emergencies … call 911 or contact campus safety directly" is shown
as an alert on the student Home screen, the photo step, the review step, and
the "Report received" screen. Checked by tests. Pass.

## Observations (not defects)

1. **Windows Time is stopped on the development PC.** This caused the
   intermittent "Could not load your account" error, now tolerated by the
   backend (PR #67). Turning Windows Time back on is a machine setting for the
   owner.
2. **The development app points at a LAN address** (`EXPO_PUBLIC_API_URL`).
   This is expected for local testing. A deployment needs HTTPS and its own
   address; deployment is not part of this roadmap.
3. **The emergency notice: fixed in LS-35 (2026-12-13).** It was marked as an
   alert, but its two lines were read as separate items. It is now one
   accessible element, read as a single alert: the heading, then the 911
   message.
4. **Not covered:** phone screen readers (VoiceOver, TalkBack) and real
   devices, because phone testing is deferred (owner decision, 2026-11-17).
   Rate limiting and penetration testing are not in the SDD scope.
