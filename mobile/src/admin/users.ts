/**
 * User roles and staff team membership for administrators (LS-26; SDD §2.2,
 * RC-01, RC-05). Accounts are created in Supabase Auth; this only assigns
 * LancerSnap roles and team scope. The backend allows these calls for
 * administrators only and enforces the rules (only staff on teams, no
 * changing your own role).
 */
import type { Role } from '@/auth/ProfileProvider';
import { apiDelete, apiFetch, apiPatch, apiPut } from '@/lib/api';
import type { Team } from '@/admin/routing';

export type AdminUser = { id: string; email: string | null; role: Role; team_ids: string[] };

export const ROLE_LABELS: Record<Role, string> = {
  student: 'Student',
  staff: 'Campus staff',
  administrator: 'Administrator',
};

export async function fetchUsersAndTeams(): Promise<{ users: AdminUser[]; teams: Team[] }> {
  const [users, teams] = await Promise.all([
    apiFetch<AdminUser[]>('/admin/users'),
    apiFetch<Team[]>('/admin/teams'),
  ]);
  return { users, teams };
}

export function setRole(userId: string, role: Role): Promise<AdminUser> {
  return apiPatch<AdminUser>(`/admin/users/${encodeURIComponent(userId)}`, { role });
}

export function addToTeam(userId: string, teamId: string): Promise<AdminUser> {
  return apiPut<AdminUser>(
    `/admin/users/${encodeURIComponent(userId)}/teams/${encodeURIComponent(teamId)}`,
    {},
  );
}

export function removeFromTeam(userId: string, teamId: string): Promise<void> {
  return apiDelete(
    `/admin/users/${encodeURIComponent(userId)}/teams/${encodeURIComponent(teamId)}`,
  );
}

/** Case-insensitive match on email. */
export function matchesSearch(user: AdminUser, query: string): boolean {
  const q = query.trim().toLowerCase();
  return !q || (user.email ?? '').toLowerCase().includes(q);
}
