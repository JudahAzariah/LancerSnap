/**
 * Report assignment and status updates for staff (LS-20; US-09, RC-03, RC-12).
 * The backend decides which changes are allowed; nothing here is trusted.
 */
import { apiFetch, apiPost, apiPut } from '@/lib/api';
import type { ReportStatus } from '@/report/status';

export type Person = { id: string; name: string };
export type TeamOption = { id: string; name: string };

export type AssignmentChange = {
  from_team: string | null;
  to_team: string | null;
  from_assignee: string | null;
  to_assignee: string | null;
  actor: string | null;
  note: string | null;
  created_at: string;
};

export type StudentUpdate = {
  to_status: ReportStatus;
  channel: string;
  delivery_state: 'pending' | 'sent' | 'failed';
  failure_reason: string | null;
  created_at: string;
  attempted_at: string | null;
};

export type Workflow = {
  status: ReportStatus;
  team: TeamOption | null;
  assignee: Person | null;
  in_manual_review: boolean;
  next_statuses: ReportStatus[];
  can_change_assignment: boolean;
  team_members: Person[];
  history: AssignmentChange[];
  student_updates: StudentUpdate[];
};

/** The longest note the backend accepts. */
export const MAX_NOTE_LENGTH = 500;

const path = (reportId: string, rest: string) => `/reports/${encodeURIComponent(reportId)}/${rest}`;

export function fetchWorkflow(reportId: string): Promise<Workflow> {
  return apiFetch<Workflow>(path(reportId, 'workflow'));
}

/** Change the status. The note, if any, is shown to the student. */
export function updateStatus(
  reportId: string,
  status: ReportStatus,
  note: string | null,
): Promise<Workflow> {
  return apiPost<Workflow>(path(reportId, 'status'), { status, note });
}

/** Assign the report to a staff member on its team, or release it (null). */
export function updateAssignee(reportId: string, userId: string | null): Promise<Workflow> {
  return apiPut<Workflow>(path(reportId, 'assignee'), { user_id: userId });
}

/** Send the report to another team. The note is for staff only. */
export function updateTeam(
  reportId: string,
  teamId: string,
  note: string | null,
): Promise<unknown> {
  return apiPut<unknown>(path(reportId, 'team'), { team_id: teamId, note });
}

export function fetchTeams(): Promise<TeamOption[]> {
  return apiFetch<TeamOption[]>('/teams');
}

/** What the button that makes each status change says. */
const ACTION_LABELS: Partial<Record<ReportStatus, string>> = {
  in_progress: 'Start work (In progress)',
  resolved: 'Mark as resolved',
  closed: 'Close the report',
};

export function statusActionLabel(status: ReportStatus): string {
  return ACTION_LABELS[status] ?? status;
}

/** One assignment-history entry in plain words. */
export function describeChange(change: AssignmentChange): string {
  const by = change.actor ? ` by ${change.actor}` : '';
  if (change.from_team !== change.to_team) {
    return `Sent from ${change.from_team ?? 'no team'} to ${change.to_team ?? 'no team'}${by}`;
  }
  if (!change.to_assignee) return `No longer assigned to ${change.from_assignee ?? 'anyone'}${by}`;
  if (change.actor === change.to_assignee) return `Accepted by ${change.to_assignee}`;
  return `Assigned to ${change.to_assignee}${by}`;
}

/** Whether the student was told, in words with a symbol, not color alone (RC-11). */
export function deliveryLabel(update: StudentUpdate): string {
  if (update.delivery_state === 'sent') return '✓ Delivered in the app';
  if (update.delivery_state === 'failed') {
    return `✕ Not delivered${update.failure_reason ? `: ${update.failure_reason}` : ''}`;
  }
  return '… Waiting to be delivered';
}
