-- LS-21: student status notifications (US-04, RC-12, RC-10, RISK-06, SDD §5.3,
-- §5.5 step 9, §5.7).
--
-- The channel is in-app notifications (project-owner decision for OQ-06,
-- 2026-11-29), behind a replaceable delivery interface in the backend. The
-- existing notifications table already records the recipient, the status
-- change that caused it, the channel, the delivery state, and any failure.
-- This adds:
--
-- * read_at: when the student opened or dismissed it (null = unread);
-- * one notification per status change and recipient, so a retried
--   delivery never shows the same update twice.
--
-- A notification is a side effect: nothing here can change a report's status.

alter table public.notifications
  add column read_at timestamptz;

create unique index notifications_one_per_status_change_idx
  on public.notifications (status_history_id, recipient_id)
  where status_history_id is not null;

-- Delivery picks up pending notifications oldest first.
create index notifications_pending_idx
  on public.notifications (created_at)
  where delivery_state = 'pending';
