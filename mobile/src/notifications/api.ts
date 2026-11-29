/**
 * The student's in-app notifications (LS-21; US-04, RC-12). Each one is about
 * a saved status change on one of their own reports. The report itself is
 * always the up-to-date source; a notification only points to it.
 */
import { apiFetch, apiPost } from '@/lib/api';
import { type ReportStatus, statusDescription, statusLabel } from '@/report/status';

export type AppNotification = {
  id: string;
  report_id: string;
  reference_code: string;
  to_status: ReportStatus;
  note: string | null;
  created_at: string;
  read: boolean;
};

export function fetchNotifications(): Promise<AppNotification[]> {
  return apiFetch<AppNotification[]>('/notifications/mine');
}

export async function fetchUnreadCount(): Promise<number> {
  return (await apiFetch<{ count: number }>('/notifications/unread-count')).count;
}

export function markRead(id: string): Promise<unknown> {
  return apiPost<unknown>(`/notifications/${encodeURIComponent(id)}/read`, {});
}

export function markAllRead(): Promise<unknown> {
  return apiPost<unknown>('/notifications/read-all', {});
}

/** "RPT-000004 is now In progress" */
export function notificationTitle(notification: AppNotification): string {
  return `${notification.reference_code} is now ${statusLabel(notification.to_status)}`;
}

export function notificationBody(notification: AppNotification): string {
  return statusDescription(notification.to_status);
}

/** The Home button's label, with the unread count in words. */
export function notificationsButtonLabel(unread: number | null): string {
  if (!unread) return 'Notifications';
  return `Notifications (${unread} new)`;
}
