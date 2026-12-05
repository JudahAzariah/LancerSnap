-- LS-30: evidence-first AI analysis and a bounded decision layer (Jev).
--
-- * ai_analyses gains evidence fields kept apart from the AI-written summary:
--   what the photo visibly shows, how clear the photo is, and whether the
--   student's note agrees with it. Older rows keep null (not recorded).
-- * ai_decisions is the audit record of each bounded decision made on a
--   validated analysis: which option was chosen from a fixed list, the raw
--   probabilities, and the policy outcome. It never holds generated prose.
-- * reports.review_reason gains the reasons the decision policy can give.

alter table public.ai_analyses
  add column visible_evidence jsonb,
  add column photo_quality text
    check (photo_quality is null or photo_quality in ('clear', 'partial', 'unclear')),
  add column note_agreement text
    check (note_agreement is null
           or note_agreement in ('agrees', 'no_note', 'unclear', 'conflicts'));

create table public.ai_decisions (
  id uuid primary key default gen_random_uuid(),
  report_id uuid not null references public.reports (id) on delete cascade,
  analysis_id uuid not null references public.ai_analyses (id) on delete cascade,
  -- Provider outcome: did the bounded decision itself succeed?
  processing_status text not null check (processing_status in ('succeeded', 'failed')),
  error_message text,
  provider text not null,
  model text,
  -- The provider's own id for the call, for audit with the provider.
  request_id text,
  -- The chosen option label exactly as offered, and the category it maps to
  -- (null when the provider chose "none of these").
  chosen_label text,
  chosen_category_id uuid references public.categories (id) on delete set null,
  -- Raw decision evidence: probability per offered option, and confidence.
  probabilities jsonb,
  confidence numeric(4, 3) check (confidence is null or (confidence >= 0 and confidence <= 1)),
  -- Probability that the evidence is enough to identify the issue, and that
  -- the photo evidence and the note describe the same issue.
  evidence_sufficient numeric(4, 3)
    check (evidence_sufficient is null or (evidence_sufficient >= 0 and evidence_sufficient <= 1)),
  evidence_consistent numeric(4, 3)
    check (evidence_consistent is null or (evidence_consistent >= 0 and evidence_consistent <= 1)),
  -- What the policy concluded from it (see backend/app/decision/policy.py).
  outcome text not null check (outcome in ('auto_route', 'manual_review')),
  outcome_reason text,
  created_at timestamptz not null default now(),
  check ((processing_status = 'failed') = (error_message is not null))
);

create index ai_decisions_report_id_idx on public.ai_decisions (report_id, created_at desc);
create index ai_decisions_analysis_id_idx on public.ai_decisions (analysis_id);

-- Backend only, like assignment_history: no policy, so signed-in clients see
-- no rows and no client role may write. Staff read it through the backend.
alter table public.ai_decisions enable row level security;
revoke all on public.ai_decisions from anon;
revoke insert, update, delete, truncate, references, trigger
  on public.ai_decisions from authenticated;

alter table public.reports drop constraint reports_review_reason_check;
alter table public.reports
  add constraint reports_review_reason_check
    check (review_reason in (
      'ai_failed',             -- AI analysis failed
      'ai_unavailable',        -- no AI analysis (turned off or never ran)
      'uncertain',             -- the AI result was uncertain
      'no_category',           -- the AI suggested no category
      'no_matching_rule',      -- no active routing rule for the category
      'decision_unavailable',  -- no bounded decision (turned off or never ran)
      'decision_failed',       -- the bounded decision failed
      'decision_no_category',  -- the bounded decision chose "none of these"
      'models_disagree',       -- the AI and the bounded decision chose different categories
      'low_confidence',        -- the bounded decision was below the probability threshold
      'insufficient_evidence', -- the evidence was not enough to identify the issue
      'conflicting_evidence'   -- the photo evidence and the note disagree
    ));
