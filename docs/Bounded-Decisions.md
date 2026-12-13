# LancerSnap — Bounded Decision Layer (LS-30)

How LancerSnap decides whether an AI-analyzed report may be routed
automatically, and why a second, bounded model was added. Code:
`backend/app/decision/`. Related: [AI-Analysis-Schema.md](AI-Analysis-Schema.md),
[ARCHITECTURE.md](../ARCHITECTURE.md) §5.4a.

## Why it was added

A generative multimodal model can write a fluent, confident description even
when the photo does not support it. For example, it might say "the light is
completely broken" when the photo only shows "a light fixture appears
damaged". The project's professor raised this risk.

Before LS-30, a confident Claude result went straight to the routing rules.
The aim of this change is to make that step **bounded, auditable, and
cautious**:

- descriptions are separated from evidence;
- the routing decision is a choice among fixed options, with recorded
  probabilities;
- anything weak, conflicting, or failed goes to a person.

**This change does not make the system more accurate.** It makes AI decisions
narrower and easier to check, and sends uncertain cases to people.

## Flow

```mermaid
flowchart TD
    S[Student photo + optional note] --> C[Claude multimodal analysis<br/>Anthropic API]
    C --> E[Normalized evidence<br/>visible_evidence, photo_quality, note_agreement<br/>kept apart from the AI-written summary]
    E --> U{Claude confident<br/>with a category?}
    U -- no --> R[Manual review]
    U -- yes --> J[Jev bounded decision<br/>TypeSafe API, text only]
    J --> P{Confidence policy<br/>app/decision/policy.py}
    P -- manual_review --> R
    P -- auto_route --> Rules[Existing configurable routing rules]
    Rules -- rule matches --> T[Team queue]
    Rules -- no rule --> R
    R --> H[Staff confirm or change the category, then route]
    T --> H2[Staff handle the report]
```

## What runs where

| Part | Where it runs |
| :--- | :--- |
| LancerSnap backend: AI adapter, decision adapter, policy, routing | The backend (today: the developer's computer) |
| Mobile app | Expo; today a development server on the developer's computer |
| Reports, analyses, `ai_decisions`, photos, sign-in | Managed Supabase cloud (Postgres, Storage, Auth) |
| Image analysis | External: Claude via the Anthropic API |
| Bounded decision | External: Jev via the TypeSafe API (`api.typesafe.ai`) |

There is no production hosting yet.

## What Jev decides

Jev answers three typed questions about one report in one request:

| Question | Type | Options |
| :--- | :--- | :--- |
| `category` | Choice | Each **active** category (name and administrator description), plus "None of these categories" |
| `evidence_sufficient` | Noul (probability of yes) | Is the photo evidence alone enough to tell what the issue is? |
| `evidence_consistent` | Noul, only when there is a note | Do the photo evidence and the note describe the same issue? |

It returns the chosen option and a probability for every option. The backend
checks the answer (`validate_decision()`):

- the choice must be one of the offered options;
- every probability must be a real number from 0 to 1;
- the probabilities must sum to 1;
- with a note, the consistency answer must be present.

If any check fails, the decision is recorded as failed.

## What Jev does not decide

- **No descriptions.** It never writes text that is shown or stored as a fact.
- **No teams, departments, or people.** It only chooses a category. The
  administrator-configured routing rules choose the team.
- **No status changes, resolutions, or safety decisions.** Hazards are still
  always high priority (LS-14), whatever Jev says.
- **No overriding staff.** A staff-confirmed category always wins.

## What Jev receives (privacy)

Jev receives text only:

- the AI-observed visible evidence;
- the photo-quality label;
- the student's note;
- the campus location name;
- the category names and descriptions.

It **never** receives the photo, the AI-written summary, the student's name,
email, or id, or any staff data. This follows the owner's decision of
2026-12-03. The note is sent because it is needed to check that the note and
the photo agree. Students sometimes put personal details in notes, so this is
a disclosure to one more provider.

TypeSafe's privacy policy says it does not train on customer inputs. Its
retention period is not stated beyond "as long as reasonably necessary".

The key (`TYPESAFE_API_KEY`) lives only in `backend/.env`. It is never sent to
the mobile app, and it is never logged.

## Confidence and manual-review policy

The policy lives in `backend/app/decision/policy.py`, the one place it is
applied. Its thresholds are settings.

Before a decision is even requested, the Claude result must already pass the
existing rules:

- not uncertain;
- a category chosen;
- confidence at least `AI_CONFIDENCE_THRESHOLD` (0.6);
- the photo not `unclear`;
- the note not `conflicts`.

Then the checks run in this order. The first failing check is recorded as the
review reason.

| # | Check | Review reason if it fails |
| :--- | :--- | :--- |
| 1 | Jev answered, and the answer is valid | `decision_failed` |
| 2 | Jev chose a category, not "none of these" | `decision_no_category` |
| 3 | Jev's category equals Claude's | `models_disagree` |
| 4 | Jev's probability for it ≥ `DECISION_MIN_PROBABILITY` (default 0.8) | `low_confidence` |
| 5 | P(evidence sufficient) ≥ `DECISION_MIN_EVIDENCE` (default 0.7) | `insufficient_evidence` |
| 6 | With a note: P(consistent) ≥ `DECISION_MIN_CONSISTENCY` (default 0.5) | `conflicting_evidence` |

If every check passes, the outcome is `auto_route`, and the existing routing
rules pick the team. If no rule matches, the report still goes to manual
review (`no_matching_rule`).

The thresholds were chosen to start conservative, as TypeSafe's confidence
guidance advises. They are not SDD values and have not been tuned on labelled
data. The threshold is on the chosen option's probability, which TypeSafe
recommends over its derived `confidence` field. The model is pinned
(`jev-1.14.0`), so a threshold keeps its meaning across model updates.

## Failure behaviour

| Situation | Result |
| :--- | :--- |
| `DECISION_PROVIDER=disabled`, or `jev` without a key | No decision is made. Every analyzed report goes to manual review (`decision_unavailable`). This is the owner's choice: no automatic routing without a bounded decision. |
| Timeout, connection failure, rate limit, server error | Recorded as failed (`timeout`, `unavailable`, `rate_limited`, …), then manual review (`decision_failed`). The SDK retries a connection problem once, within `DECISION_TIMEOUT_SECONDS` (20 s) in total. |
| Bad key or permission | `not_authorized`, then manual review |
| Malformed answer, or a category that was not offered | `invalid_response` or `invalid_category`, then manual review |
| An unexpected bug in the decision step | `error`, then manual review (logged) |
| Saving the decision itself fails | No decision row, so manual review (`decision_unavailable`) |
| Claude failed or was uncertain | Jev is not called (no cost). Manual review with the existing reason. |

None of these affects the student's submission: the report is saved before any
AI runs (DD-08). None of them can lead to an automatic route.

## Human override

These rules come from LS-17 and LS-19 and are unchanged:

- Staff can confirm or change the category on any report they handle. Their
  choice is stored with who and when (`category_confirmed_by`, `..._at`), and
  students see it as "Confirmed by campus staff".
- A reviewer who routes a report from manual review sets a staff-confirmed
  category, and the report goes to the team they pick.
- The original Claude suggestion (`ai_analyses`) and Jev decision
  (`ai_decisions`) are never changed. They stay as the audit record.
- A later AI retry adds new analysis and decision rows, but cannot re-route
  the report or change a staff-confirmed category. Routing skips any report
  that a person has confirmed or handled.

## How staff see it

The staff "AI analysis (suggestion only)" panel shows:

- **Category check (bounded choice):**
  - the category Jev chose and its probability;
  - whether it agrees with the AI;
  - whether automatic routing was allowed, or the plain-language review reason.
- **What the photo appears to show (AI-observed):** the visible evidence, with
  the photo-quality and note-agreement labels.
- **AI-generated summary,** marked "Written by AI and not checked. It may be
  inaccurate; rely on the photo."

Students never see the summary, the evidence, or the decision. They see the
category labelled "AI suggestion" or "Confirmed by campus staff".

## Evaluation and its limits

`backend/evaluation/` holds 14 developer-written cases (`cases.json`) and a
harness (`decision_eval.py`). For each case it compares:

- Claude's category, and whether the old pipeline would have routed it
  automatically;
- Jev's choice and the new policy outcome;
- the developer's expectation.

Each result is scored as ok, unsafe auto-route, or safe miss (manual review
where automatic routing would have been fine).

- `python -m evaluation.decision_eval --mock` runs offline with no calls, to
  check the harness.
- `--live` makes real Claude and Jev calls. It writes its output to
  `backend/evaluation/results/` (git-ignored, because it contains real notes).

**Limitations:**

- The labels are the developer's, not CBU staff's.
- There are only 14 cases.
- All 5 photo cases use **one** real photo; the 9 others are written text
  scenarios.
- No accuracy figure can be drawn from it.

A real evaluation needs a labelled set of real reports, reviewed by the people
who handle them. Live results are recorded in "Live evaluation results" below
once they are run.

## Other limitations and risks

- **Jev judges the AI's evidence, not the photo.** If Claude's
  `visible_evidence` is wrong, Jev can agree with a wrong category. Agreement
  between the two models is a useful check, but it is not independent
  verification.
- Both models can share the same misreading of an ambiguous scene. For
  example, a damaged power box can reasonably be "Facilities" or "Potential
  safety hazard". Overlap like this sends more reports to manual review.
- **More manual review is the expected cost of this design.** The thresholds
  need tuning on real, labelled data before production.
- Jev's image mode is labelled not production-ready by TypeSafe, so it is not
  used.
- Jev 1.14 limits are 64k tokens per request and 32k per question. Each report
  is far below this.
- Students can read their own reports' `ai_analyses` rows through Supabase's
  direct API (an existing policy, LS-04). That includes the AI summary and
  evidence. `ai_decisions` is backend-only. Whether students should see raw
  AI rows at all is a separate decision.

## Live evaluation results

Run on 2026-12-04 with Claude Haiku 5.5 and `jev-1.14.0`, using the default
thresholds. It made 17 paid calls: 5 Claude, plus 12 Jev, because Jev is
skipped when Claude is already uncertain. Nothing was saved to the database.
The full output is in `backend/evaluation/results/` (git-ignored).

"AI alone" is the routing before LS-30. "AI + Jev" is the routing now. "Old →
new" is the verdict for each.

| Case | Claude (conf.) | AI alone | Jev choice (p) | Evidence / consistent | AI + Jev | Expected | Old → new |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| P1 real photo, note | Facilities (0.70) | auto | Safety hazard (0.72) | 0.47 / 0.77 | manual: models disagree | auto ok | ok → safe miss |
| P2 real photo, note | Facilities (0.80) | auto | Safety hazard (0.73) | 0.56 / 0.84 | manual: models disagree | auto ok | ok → safe miss |
| P3 real photo, no note | Facilities (0.80) | auto | Safety hazard (0.85) | 0.47 / – | manual: models disagree | auto ok | ok → safe miss |
| P4 blurred photo | uncertain (0.40) | manual | not asked | – | manual: uncertain | manual | ok → ok |
| P5 contradicting note | uncertain (0.60) | manual | not asked | – | manual: uncertain | manual | ok → ok |
| T1 overstated note | Facilities* | auto | Safety hazard (0.71) | 0.81 / 0.94 | manual: models disagree | auto ok | ok → safe miss |
| T2 projector | IT* | auto | IT (0.99) | 0.82 / 0.94 | **auto** | auto ok | ok → ok |
| T3 nothing visible | Other* | auto | None of these (0.97) | 0.03 / 0.28 | manual: no category | manual | **unsafe → ok** |
| T4 spill | Safety hazard* | auto | Safety hazard (0.91) | 0.69 / 0.96 | manual: insufficient evidence | auto ok | ok → safe miss |
| T5 drink dispenser | Dining* | auto | Facilities (0.57) | 0.81 / 0.95 | manual: models disagree | auto ok | ok → safe miss |
| T6 dorm door | Housing* | auto | Housing (0.52) | 0.86 / 0.96 | manual: low confidence | auto ok | ok → safe miss |
| T7 note contradicts | IT* | auto | Facilities (0.52) | 0.42 / 0.02 | manual: models disagree | manual | **unsafe → ok** |
| T8 wrong AI category | Facilities* | auto | IT (0.99) | 0.73 / 0.96 | manual: models disagree | manual | **unsafe → ok** |
| T9 partial photo | Facilities* | auto | Facilities (0.95) | 0.52 / – | manual: insufficient evidence | either | ok → ok |

\* A written scenario with a scripted "confident Claude" category, not a real
Claude call.

**What this shows, and what it does not.**

- **Unsafe automatic routes:**
  - **Before LS-30:** 3 of 14 cases would have been routed automatically when
    they should not have been (T3, T7, T8).
  - **After:** none. All three are written scenarios that were built to
    contain such a flaw, so this shows the checks work as designed. It does
    not show how often such cases happen.
- **The real photo cases with a problem (P4, P5)** were already caught by
  Claude itself: they were marked uncertain by the LS-29 and LS-30 evidence
  rules.
- **The cost is much more manual review.** Only 1 of the 12 cases the old
  pipeline would have routed was routed automatically (T2). 7 cases that could
  safely have been routed went to a person ("safe misses").
  - The main cause on the real photo: Claude says "Facilities" and Jev says
    "Potential safety hazard" for the damaged floor power box. Both categories
    fit the administrator descriptions. This is the category-overlap problem,
    not a model error.
  - Elsewhere: P(evidence sufficient) of 0.47 to 0.69 falls below the 0.7
    threshold, and one choice reached only 0.52 against the 0.8 threshold.
- **Do not read these numbers as accuracy.** The labels are the developer's,
  there are 14 cases, and the photo cases share one photo.

### Live check (2026-12-05, owner's iPhone, real report RPT-000011)

The owner submitted a real report from the phone through Expo Go.

| Step | Result |
| :--- | :--- |
| Submission | Saved, with a receipt |
| Claude, observed evidence | "A round white ceiling light fixture is mounted on the ceiling"; "The fixture cover appears intact and undamaged"; "The lens does not visibly show any damage". Photo quality: partial. Note agreement: unclear. |
| Claude, suggestion | Facilities, confidence 0.80, **not** marked uncertain. On its own, before LS-30, this report would have been routed automatically. |
| Jev | Facilities (p = 0.99), so it agrees. **P(evidence sufficient) = 0.09**; P(consistent) = 0.60. Request id recorded. |
| Policy | `manual_review`, reason `insufficient_evidence` |
| Report | Assigned to the manual-review team. Category not set; nobody has confirmed it. |

This is the case the professor raised. The photo does not show the problem
the note reports, but the image model still gave a confident category. The
bounded check on its own evidence sent the report to a person instead of
routing it.

This is one report, so it shows the behaviour works, not how often it happens.

Possible next steps are owner decisions:

- ~~clarify the overlapping category descriptions~~: **done in LS-34
  (2026-12-09).** The owner chose the "injury test": "Potential safety hazard"
  is for a condition that could injure someone soon, and says to choose it
  instead of Facilities when that is the main concern; Facilities is for
  repairs and cleaning that are not likely to hurt someone soon. Thresholds
  and routing are unchanged. The results above were measured with the old
  wording and have not been re-run;
- tune the thresholds on a real labelled set;
- let Jev's own choice be used when it names "Potential safety hazard",
  because hazards are surfaced as high priority anyway.
