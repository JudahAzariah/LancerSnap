# LancerSnap Architecture

**Document purpose:** Persistent technical context for developers and AI coding agents  
**Project:** LancerSnap — AI-Assisted CBU Campus Reporting Application  
**Architecture baseline:** Software Design Document (SDD) v0.2  
**Implementation plan:** `docs/Implementation-Plan.md`  
**Repository:** `https://github.com/JudahAzariah/LancerSnap`

---

## 1. Purpose and Authority

This file records the durable architecture that contributors and AI coding agents must preserve when implementing LancerSnap. It describes the system boundaries, major components, data flow, technology choices, and architectural constraints. It is not a replacement for the SDD or the Implementation Plan.

Use these artifacts in this order:

1. **SDD v0.2** (`docs/LancerSnap_Software_Design_Document_v0.2.pdf`) defines the approved product scope, user stories, requirements, and design decisions.
2. **Implementation Plan** (`docs/Implementation-Plan.md`) defines the five implementation phases, candidate work items, dependencies, acceptance criteria, and sequencing.
3. **GitHub Issues and the LancerSnap Development Roadmap Project** track the detailed work, current status, and human review state.
4. **This file** preserves long-lived technical structure and boundaries that apply across individual issues.

If an implementation detail is not specified in these artifacts, do not silently invent a product requirement, CBU operational process, external integration, or architectural commitment. Record the open question and request a human decision when it affects scope, security, data contracts, or operational behavior.

## 2. Product and System Boundary

LancerSnap is a mobile-first campus issue reporting and workflow-support application for California Baptist University (CBU).

The primary student workflow is:

**Sign in → Snap & Report → Capture/select photo → Confirm campus location → Optional note → Submit → Receive report receipt → Track status.**

After submission, the backend can request AI analysis, validate and persist the advisory result, apply administrator-configured routing rules, and make the report available to an authorized staff queue. Authorized staff review the report and make operational decisions. Students see the current persisted status and configured updates.

The system supports three principal application roles:

- **Student:** submits a photo-first campus issue report and tracks their own reports.
- **Campus staff:** reviews reports within an authorized team/office scope, reviews AI suggestions, updates permitted statuses, and resolves issues.
- **LancerSnap administrator:** manages supported categories, routing configuration, authorized access configuration, and aggregated report-trend views.

Operational teams are represented as configurable teams or role-based queues. Examples in the SDD (such as Housing/Residential Assistants, Facilities, Dining, Building Administration, and IT/Technology Support) are candidates, not confirmed statements of official CBU ownership. Validate actual CBU mappings before production use.

### Explicit system exclusions

The architecture must not introduce the following into the current MVP:

- Harassment, disciplinary, or sensitive personal-complaint workflows.
- Direct emergency-service dispatch or integration with 911, police, fire, or EMS.
- Facial recognition or identification of people from submitted photographs.
- Continuous GPS tracking.
- Automated consequential administrative, disciplinary, safety, or staff decisions.
- Replacement of CBU work-order, facilities-management, or case-management systems.
- Full campus-wide integration with every university information system.
- Native desktop applications or advanced predictive campus forecasting.

LancerSnap is not an emergency-response system. The application must direct users who need immediate assistance to the appropriate emergency service or campus emergency channel.

## 3. Selected Technology and Service Boundaries

| Layer | Technology / Service | Responsibility and boundary |
|---|---|---|
| Mobile client | React Native + Expo | Cross-platform mobile experience for students and role-restricted staff/administrator interfaces. |
| Backend | FastAPI (Python) | API endpoints, request validation, application business logic, report operations, authorization enforcement, routing orchestration, and external-service coordination. |
| Relational data | PostgreSQL | Persistent records for users/roles, reports, categories, locations, routing rules, status history, AI metadata, duplicate candidates, and notification metadata. |
| Managed platform | Supabase | Managed authentication, PostgreSQL services, and protected object storage for the prototype. |
| AI provider | External multimodal AI service: Claude via the Anthropic API (OQ-03 decision, see §10), behind the backend's provider adapter | Analyzes approved report image/note content and returns structured advisory classification, details, priority, and potential-duplicate information. |
| Bounded decision provider | Jev (TypeSafe System One) via the TypeSafe API (LS-30, see §10), behind the backend's decision adapter | Chooses among **predefined options only** (the active categories or "none of these"; is the evidence sufficient; do photo and note agree) from text evidence, and returns probabilities. Writes no descriptions and names no team or person. |
| Notifications | Notification service: in-app notifications (OQ-06 decision, see §10), behind a replaceable channel interface | Delivers configured student-facing status updates based on persisted report events. |
| Location reference | Supported CBU campus location data | Supplies building/location choices in the reporting flow. It is not continuous device tracking. |

The AI provider (OQ-03), the bounded decision provider (LS-30), and the notification channel (OQ-06) were selected by the project owner (§10). Do not select or hard-code any other provider, credentials, delivery channel, or cost commitment without an approved decision.

## 4. High-Level Architecture

```mermaid
flowchart LR
    Student[Student] --> Mobile[React Native + Expo Mobile App]
    Staff[Authorized Staff] --> Mobile
    Admin[Administrator] --> Mobile

    Mobile -->|Authenticated requests| API[FastAPI Backend API]
    API --> Auth[Authentication and Authorization<br/>Supabase]
    API --> DB[(PostgreSQL / Supabase)]
    API --> Media[Protected Object Storage\nSupabase]
    API --> AI[AI Processing Adapter]
    AI --> Provider[External Multimodal AI Provider<br/>Claude via Anthropic API]
    AI -->|normalized text evidence| Decision[Bounded Decision Adapter<br/>+ confidence policy]
    Decision --> Jev[External Bounded Decision Provider<br/>Jev via TypeSafe API]
    API --> Duplicate[Duplicate Detection]
    Decision -->|auto_route or manual_review| Routing[Configurable Routing Engine]
    Routing --> Config[(Categories, Locations,\nRouting Configuration)]
    Routing --> Queue[Authorized Team / Office Queue]
    Queue --> Staff
    API --> Workflow[Report Workflow Service]
    Workflow --> DB
    Workflow --> Notify[Notification Service]
    Notify --> Student
    API --> Analytics[Administrator Analytics]
    Analytics --> DB
```

The diagram is logical rather than a deployment topology. **Where things run today:** the mobile app and the FastAPI backend run on the developer's computer (Expo dev server and uvicorn; phones reach them through development tunnels, LS-28). PostgreSQL, authentication, and protected storage are **managed Supabase cloud services**. Claude (Anthropic) and Jev (TypeSafe) are **external managed APIs** called only by the backend. There is no production hosting yet; the AWS App Runner arrangement in the project slides is a plan, not a deployment. Exact API routes, database table names, hosting arrangement, and third-party provider choices are implementation decisions unless separately approved and documented.

## 5. Component Responsibilities

### 5.1 Mobile Application

- Presents the photo-first **Snap & Report** flow.
- Lets a student capture/select a photo, confirm a supported campus location, optionally add a note, and submit.
- Displays an honest submission receipt or failure state and a report identifier after successful submission.
- Provides the student's own report list, report details, current status, and permitted reopen action.
- Presents role-restricted staff and administrator experiences.
- Labels AI-generated values as suggestions and does not present them as confirmed facts.
- Does not require the student to choose the responsible CBU team.
- Does not request continuous GPS tracking.

### 5.2 Authentication and Authorization

- Establishes authenticated user identity and application role context.
- Supports student, campus staff, and administrator permissions.
- Restricts students to their own reports.
- Restricts staff to reports within their authorized team/office scope.
- Restricts category/routing configuration and administrative analytics to authorized administrators.
- Treats backend authorization as authoritative; hiding a screen or control in the client is not sufficient security.

### 5.3 Backend API

- Validates authenticated requests, report input, supported locations, and media references.
- Creates the report record and returns a unique identifier/receipt.
- Coordinates AI analysis, duplicate detection, routing, status transitions, and notifications.
- Enforces authorization and business rules for report access and state changes.
- Remains the authoritative application boundary for persisted report state.

### 5.4 AI Processing Adapter

- Sends only approved report content to the selected external multimodal provider.
- Validates the provider response against an application-defined structured schema before persistence or downstream use.
- Records suggested category, summary/details, priority suggestion, uncertainty/confidence information, processing status, and provider metadata as appropriate to the approved schema.
- Clearly distinguishes model-generated suggestions from staff-confirmed values.
- Handles provider timeouts, unavailable service, invalid responses, and other failures without losing an otherwise valid report submission.
- Keeps provider credentials and secrets server-side; never embed them in the mobile application or commit them to the repository.

- **Evidence first (LS-30):** the response separates what the photo visibly shows (`visible_evidence`, in cautious words), how clear the photo is (`photo_quality`), and whether the note agrees (`note_agreement`) from the AI-written `summary`, which is labelled to staff as AI-generated and possibly inaccurate. An unclear photo or a conflicting note always makes the result uncertain.

The AI service is an external dependency, not the system of record and not an authorization authority. It must not independently assign consequential work, change a report's status, resolve a report, or make a safety or administrative decision.

### 5.4a Bounded Decision Layer (LS-30)

Code: `backend/app/decision/` (only `jev.py` imports the TypeSafe SDK; key `TYPESAFE_API_KEY`, server-side only). Full description: [docs/Bounded-Decisions.md](docs/Bounded-Decisions.md).

- Runs only after a **confident** multimodal analysis with a category. It receives text only: the visible evidence, photo quality, the student's note, the campus location name, and the active categories with their administrator descriptions. Never the photo, the AI summary, or the student's identity.
- Jev chooses among predefined options and returns probabilities. Its answer is validated against the offered options by the backend.
- `policy.py` is the single place that decides whether automatic routing may continue. It requires the AI and Jev to agree, Jev's probability for the category to reach `DECISION_MIN_PROBABILITY`, the evidence to be sufficient (`DECISION_MIN_EVIDENCE`), and, with a note, consistent (`DECISION_MIN_CONSISTENCY`). Anything else, any failure, or the layer being turned off sends the report to manual review with a recorded reason.
- Each decision, with its raw probabilities, model, and provider request id, is stored in `ai_decisions` (backend-only) for audit.
- Jev does **not** route, name teams or people, write descriptions, change status, or override staff. Routing stays the configurable routing engine (§5.6), and a staff-confirmed category always wins.

### 5.5 Duplicate Detection

- Evaluates available report attributes such as category, location, submission time, text similarity, and image similarity where supported.
- Returns potential-overlap suggestions for staff review.
- Does not automatically merge, delete, or close reports.
- Preserves separate reports when staff determine that similar submissions refer to different issues.

The exact detection technique and whether image similarity is needed remain open implementation decisions. Start with the attributes and staged evaluation described in the SDD and Implementation Plan; do not introduce a vector database or other technology without an approved design decision.

### 5.6 Routing Engine

- Applies active administrator-configured rules using supported report attributes, particularly category and location; priority may be considered where the approved configuration defines it.
- Directs a report to a configured organizational team or role-based queue, not permanently to an individual employee.
- Supports manual-review fallback when classification or routing is uncertain or no valid destination is configured.
- Allows authorized staff workflows to correct or reassign a report when permitted.
- Does not hard-code unverified department names, personal contacts, or assumed CBU procedures into the student interface or scattered application logic.

The actual CBU category-to-team mapping must be validated with CBU before production use.

### 5.7 Report Workflow Service

- Enforces allowed report status transitions on the backend.
- Supports report assignment/acceptance, status updates, resolution, and permitted reopening.
- Records status history with the previous/new status, actor, timestamp, and optional staff update/resolution note.
- Ensures unauthorized users cannot change report status.

The SDD defines the statuses `Submitted`, `Assigned`, `In Progress`, `Resolved`, `Reopened`, and `Closed`. The permitted transitions are one table in `backend/app/workflow.py` (LS-20), enforced by the backend for every change:

| From | To | Who |
| :--- | :--- | :--- |
| (new) | Submitted | the student, by submitting |
| Submitted | Assigned | the routing engine or a manual reviewer |
| Assigned | In Progress | staff handling the report |
| In Progress | Resolved | staff handling the report |
| Resolved | Closed | staff handling the report |
| Resolved | Reopened | the student who submitted it (LS-22) |
| Reopened | In Progress | staff handling the report |

"Staff handling the report" means staff on its assigned team, or an administrator. Sending a report to another team puts it back to `Assigned` for that team. Status changes are recorded in `status_history` (shown to the student, without who made them); team and assignee changes are recorded in the staff-only `assignment_history`.

**Resolving and reopening (LS-22):** moving a report to `Resolved` needs a resolution note for the student, which is shown with the report while it is `Resolved` or `Closed` and sent in the status notification. The student who submitted it can reopen it with `POST /reports/{id}/reopen` (an optional reason) only while it is `Resolved`; it stays with its team, whose queue shows it as `Reopened` for staff to work again. Students never set any other status.

**`Closed` (decided by the project owner, 2026-11-28):** `Closed` is a distinct staff action after `Resolved`, made by staff handling the report. It is final: no transition leaves `Closed`, and a student can reopen a report only while it is `Resolved`.

### 5.8 Database and Protected Media Storage

- Persists application records in PostgreSQL.
- Stores uploaded photographs separately in protected object storage.
- Keeps media private by default and applies access checks consistent with report permissions.
- Stores references/metadata for media rather than making uploaded files publicly accessible by default.
- Stores photos **without camera metadata** (LS-31): the app re-encodes each photo before upload, and the backend re-encodes it again at submission and replaces the stored file, so no GPS position, date, or device information is kept. A photo that cannot be cleaned is refused.
- Persists report state and status history as the authoritative record.

Exact table names, column types, indexes, constraints, and relationships are to be defined during database implementation and captured in migrations/schema documentation. Do not assume this conceptual file has already selected those details.

### 5.9 Notification Service

- Creates configured student-facing status updates from persisted report events.
- Tracks notification attempt/delivery state and failure metadata as appropriate.
- Treats notification delivery as a side effect separate from the report state.
- Does not roll back or falsify a saved report status when delivery fails.

**Channel: in-app notifications** (project-owner decision for OQ-06, 2026-11-29; LS-21). Implemented in `backend/app/notifications.py`:

- `record_status_change` saves the `status_history` row and, in the same transaction, a `pending` notification for the report's submitter. A status change that is not saved creates no notification. Changes the student made themselves (submitting, reopening) are not notified.
- A background worker delivers pending notifications through a `NotificationChannel`, one transaction each, recording `sent` or `failed` with a short reason. It never touches `reports` or `status_history`.
- The in-app channel needs no outside service: a delivered notification appears in the student's Notifications list. Notifications say the new status and any staff note, never who made the change or which team has the report.
- Another channel (push, email) is another `NotificationChannel` implementation; it requires an approved decision first.

### 5.10 Administrator Configuration and Analytics

- Allows authorized administrators to create, update, and deactivate supported categories.
- Allows authorized administrators to configure category/location/team routing rules.
- Allows authorized administrators to set each user's LancerSnap role and put campus staff on teams (the "Users & teams" screen, LS-26, using the LS-04 admin endpoints). Accounts themselves are created in Supabase Auth.
- Produces aggregate report views by supported category, location, status, or time period.
- Uses persisted report data as the basis for analytics rather than independent counters that can drift.

**Report trends (LS-23):** `GET /admin/analytics` (administrators only) computes, on each request from `reports` and `status_history`:

- report counts by status, category, location, and day, week, or month;
- resolution-time figures: count, average, median, fastest, slowest;
- how many reports were reopened.

It can be filtered by submission date (inclusive UTC days), category, and location. A report belongs to the period in which it was submitted.

**Resolution time** (project-owner decision, 2026-11-29) is the time from submission to the **first** time the report was marked `Resolved`. Reopening does not change it.

The figures are descriptive only, with no predictions or forecasts (SDD §2.4).

## 6. Primary Data Flow

1. The student authenticates and opens **Snap & Report**.
2. The student captures or selects a photograph, confirms a supported campus location, and optionally adds a note.
3. The mobile client submits the report to the backend.
4. The backend validates the authenticated user, input, location, and media reference.
5. The backend stores the report and protected photograph reference, then returns a report identifier/receipt. A valid report submission must remain possible if the external AI service is unavailable.
6. When available, the backend requests AI analysis. The response is schema-validated and persisted as advisory information, with the observed evidence kept apart from the AI-written summary, including uncertainty where applicable.
6a. For a confident analysis, the bounded decision layer (§5.4a) chooses a category from the configured list using only the normalized text evidence, and the confidence policy decides whether automatic routing may continue. The decision and its raw probabilities are recorded for audit.
7. Duplicate detection may identify potentially similar reports; suggestions remain reviewable and do not automatically merge or close reports.
8. The routing engine applies the active category/location/team configuration only when the policy allowed automatic routing. If classification, the bounded decision, or routing is uncertain, failed, conflicting, or missing, or no valid destination exists, the report enters the configured manual-review path.
9. Authorized staff review the report, AI suggestions, and any duplicate indication, then decide what action to take.
10. Staff update the report status or resolve the issue. The backend validates the transition and records status history.
11. The student sees the current persisted status and receives configured status notifications. A notification failure does not erase or alter the saved status.

## 7. Conceptual Data Areas

The SDD defines the following logical data areas. This list is conceptual; exact schema decisions belong in database migrations and implementation documentation.

| Data area | Representative information |
|---|---|
| Users and roles | Authenticated user identifier, role, and authorized team/office membership. |
| Reports | Report identifier, submitter, category, optional description/note, location, timestamps, current status, and assigned team. |
| Report media | Protected storage object reference, authorization context, and upload metadata. |
| Locations | Supported campus building/location identifiers and display names. |
| Categories | Administrator-managed supported categories and active/inactive state. |
| Routing rules | Category/location conditions, destination team, active state, and configuration history where required. |
| AI analysis | Suggested category, summary/details, suggested priority, uncertainty/confidence information, processing status, and provider metadata. |
| Duplicate candidates | Potentially related report identifiers, similarity signals, review state, and staff disposition. |
| Status history | Previous/new status, actor, timestamp, and optional staff resolution/update note. |
| Notifications | Notification event, recipient, channel, delivery state, and failure metadata. |

## 8. Security, Privacy, and Reliability Rules

These architectural rules implement the SDD constraints and must be preserved across issues:

1. **Backend authorization is authoritative.** Enforce access on protected operations; client-side visibility rules alone are not security.
2. **Student data is scoped.** A student can read only their own reports.
3. **Staff data is scoped.** Staff can access only reports within their authorized team/office scope.
4. **Admin operations are restricted.** Category/routing configuration and analytics require administrator authorization.
5. **Media is private by default.** Original uploaded photos must not be publicly accessible by default.
6. **Secrets stay server-side.** AI provider credentials and other secrets must not be embedded in the mobile app or committed to GitHub.
7. **AI output is untrusted advisory data.** Validate its schema, preserve uncertainty, and never use it as sole authority for consequential action.
8. **Report persistence is independent of AI availability.** A valid report must remain submittable when external AI analysis fails; analysis can be retried or sent for human review.
9. **Failure states must be truthful.** Database, storage, AI, routing, and notification failures must be visible and must not produce a false success state.
10. **Notifications are not the system of record.** Persisted report status remains authoritative when notification delivery fails.
11. **Duplicate suggestions are non-destructive.** Do not automatically merge, delete, or close reports based on similarity.
12. **No continuous location tracking.** Use supported campus location choices; do not add continuous GPS tracking.
13. **Emergency limitations are visible.** LancerSnap does not dispatch emergency services.
14. **Accessible interaction is required.** Core reporting, tracking, and staff operations need readable labels, sufficient contrast, and indicators that do not rely on color alone.

## 9. Implementation Dependencies

The Implementation Plan owns the detailed phase plan and candidate issues. At the architecture level, preserve this dependency order:

1. **Foundation:** mobile/backend project structure, authentication, roles, database foundation, location/category reference data, and access policies.
2. **Photo-based reporting:** protected media, location selection, report submission, receipt, and student report views.
3. **AI and routing:** validated AI integration/schema, classification, priority/uncertainty handling, duplicate suggestions, configurable routing, and manual-review fallback.
4. **Staff workflow:** authorized queues, report details, assignment, status transitions, notifications, resolution, and reopening.
5. **Analytics and validation:** aggregated views, security/privacy/accessibility checks, failure-path tests, end-to-end validation.

Do not implement downstream behavior before its required data contract and authorization boundary exist. The Implementation Plan and GitHub Issues provide the detailed sequencing and dependencies.

## 10. Open Architecture Decisions

The following decisions are intentionally not made by this file because the SDD identifies them as open. Decisions and interim choices since made by the project owner are marked in the table:

| SDD reference | Open decision | Rule for implementation agents |
|---|---|---|
| OQ-01 | CBU team and category routing | Do not invent official team ownership. Use configurable placeholder/reference data until validated. **LS-16 (project owner, 2026-11-18):** the SDD §1.3 example teams and four example category rules are seeded, every one named "(example, unverified)"; still open until CBU validates. |
| OQ-02 | Staff workflow integration | Do not assume full integration with existing CBU systems; implement only the approved MVP workflow. |
| OQ-03 | AI provider and model | **Decided by the project owner (2026-11-16): Claude via the Anthropic API.** The provider stays behind the adapter in `backend/app/ai/` (only `claude.py` imports the SDK); the model is configuration (`AI_MODEL`, default `claude-haiku-5-5` for cost, chosen 2026-11-18), and the key is server-side only (`ANTHROPIC_API_KEY`). Switching providers means adding another adapter. |
| LS-30 | Bounded decision provider | **Decided by the project owner (2026-12-03): Jev (TypeSafe System One) as a bounded decision layer**, after a professor raised the risk of plausible but unsupported AI descriptions. Behind `DecisionProvider` in `backend/app/decision/` (only `jev.py` imports `typesafe-sdk`, pinned 0.7.6); model `DECISION_MODEL` pinned to `jev-1.14.0`; key server-side only (`TYPESAFE_API_KEY`). Turned off (`DECISION_PROVIDER=disabled`) means **no automatic routing**: every report goes to manual review (owner's choice). Jev receives the AI-observed evidence, the note, the location name, and the category list (owner's choice), never the photo or identity. |
| OQ-04 | Duplicate detection approach | Evaluate category, location, time, and text first; image similarity is conditional on need and feasibility. |
| OQ-05 | Campus location reference | Use a supported, maintainable location list; confirm its content and owner. |
| OQ-06 | Notification provider | **Decided by the project owner (2026-11-29): in-app notifications** (LS-21), with no outside provider, cost, or device registration. The channel stays behind `NotificationChannel` in `backend/app/notifications.py`, so push or email can be added later with an approved decision. |
| OQ-07 | Production single sign-on | Do not claim or implement production CBU SSO without approval and access. |

The SDD left the exact `Closed` status semantics open; the project owner decided them on 2026-11-28 for LS-20 (§5.7).

## 11. Architecture Change Rules for AI Coding Agents

Before changing architecture-sensitive code, an agent must:

1. Read this file, the relevant SDD requirements, and the linked GitHub Issue.
2. Identify which component owns the behavior and preserve the component boundaries above.
3. Preserve backend authorization, private media storage, server-side secrets, and human-owned decisions.
4. Avoid coupling the mobile UI directly to an external AI provider or embedding provider credentials in the client.
5. Validate and persist AI output as advisory information before downstream use.
6. Keep report submission and status persistence reliable when optional external services fail.
7. Keep categories, locations, routing destinations, and notification provider choices configurable where the SDD requires configuration or leaves the choice open.
8. Avoid adding out-of-scope features or unapproved CBU integrations.
9. Update architecture documentation when an approved change alters component responsibilities, data flow, trust boundaries, or technology choices.
10. If a required decision is unresolved, stop at the boundary, document the assumption, and ask the human project owner rather than silently choosing.

---

## 12. Traceability Reference

| Architecture topic | SDD references |
|---|---|
| Student photo-first submission and location | US-01, US-06; DD-01, DD-02 |
| AI classification and uncertainty | US-02, US-08; RC-02; DD-03 |
| Student status, resolution updates, and reopening | US-03, US-04, US-05; RC-12 |
| Staff access, status updates, and resolution | US-07, US-09, US-10; RC-01, RC-03 |
| Routing and team queues | US-11; RC-04, RC-05; DD-04, DD-05 |
| Duplicate suggestions | RC-06; DD-06 |
| Safety priority and emergency boundary | RC-07, RC-08; DD-09 |
| Protected media and service failures | RC-09, RC-10; DD-08 |
| Accessibility | RC-11 |
| Administrator categories and analytics | US-12, US-13 |
| MVP scope boundary | DD-10 |

For the full normative wording, consult SDD v0.2. This table is a navigation aid, not a replacement for the requirements.
