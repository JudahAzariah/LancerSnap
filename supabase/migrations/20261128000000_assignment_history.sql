-- LS-20: assignment audit trail (US-09, RC-03, RC-12, RISK-02, SDD §5.3).
--
-- Status changes are already recorded in status_history, which the student
-- sees. Who handles a report is different: the student is never told which
-- team or staff member has it (LS-16), so team and assignee changes are kept
-- here instead, readable by the backend only.
--
-- One row per change: accepting a report, assigning it to a team member,
-- releasing it, or reassigning it to another team. A null actor means the
-- system made the change.

create table public.assignment_history (
  id uuid primary key default gen_random_uuid(),
  report_id uuid not null references public.reports (id) on delete cascade,
  from_team_id uuid references public.teams (id) on delete set null,
  to_team_id uuid references public.teams (id) on delete set null,
  from_assignee_id uuid references public.profiles (id) on delete set null,
  to_assignee_id uuid references public.profiles (id) on delete set null,
  actor_id uuid references public.profiles (id) on delete set null,
  -- Staff-only reason, for example why a report was sent to another team.
  note text check (note is null or length(note) <= 500),
  created_at timestamptz not null default now()
);

create index assignment_history_report_id_idx
  on public.assignment_history (report_id, created_at);

-- Backend only. Like the other tables (LS-04): row-level security with no
-- policy, so a signed-in client sees no rows, and no client role may write.
alter table public.assignment_history enable row level security;
revoke all on public.assignment_history from anon;
revoke insert, update, delete, truncate, references, trigger
  on public.assignment_history from authenticated;
