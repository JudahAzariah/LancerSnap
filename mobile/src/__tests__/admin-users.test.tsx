import { fireEvent, render, screen } from '@testing-library/react-native';

import {
  type AdminUser,
  addToTeam,
  fetchUsersAndTeams,
  matchesSearch,
  removeFromTeam,
  setRole,
} from '@/admin/users';
import UsersScreen from '@/app/(app)/admin/users';
import { teamsLine, useProfile } from '@/auth/ProfileProvider';
import { ApiError } from '@/lib/api';

jest.mock('@/lib/supabase', () => ({ supabase: null }));
jest.mock('@/auth/ProfileProvider', () => ({
  ...jest.requireActual('@/auth/ProfileProvider'),
  useProfile: jest.fn(),
}));
jest.mock('@/admin/users', () => ({
  ...jest.requireActual('@/admin/users'),
  fetchUsersAndTeams: jest.fn(),
  setRole: jest.fn(),
  addToTeam: jest.fn(),
  removeFromTeam: jest.fn(),
}));

const TEAMS = [
  {
    id: 't-it',
    name: 'IT (example)',
    description: null,
    is_active: true,
    is_manual_review: false,
    member_count: 0,
  },
  {
    id: 't-fac',
    name: 'Facilities (example)',
    description: null,
    is_active: true,
    is_manual_review: false,
    member_count: 1,
  },
  {
    id: 't-old',
    name: 'Old team',
    description: null,
    is_active: false,
    is_manual_review: false,
    member_count: 0,
  },
];
const ADMIN: AdminUser = {
  id: 'me',
  email: 'admin@example.edu',
  role: 'administrator',
  team_ids: [],
};
const STAFF: AdminUser = { id: 'u-staff', email: 'staff@example.edu', role: 'staff', team_ids: [] };
const STUDENT: AdminUser = {
  id: 'u-student',
  email: 'student@example.edu',
  role: 'student',
  team_ids: [],
};

beforeEach(() => {
  jest.clearAllMocks();
  jest.mocked(useProfile).mockReturnValue({
    status: 'ready',
    profile: { id: 'me', email: 'admin@example.edu', role: 'administrator', team_ids: [] },
    retry: jest.fn(),
  });
  jest
    .mocked(fetchUsersAndTeams)
    .mockResolvedValue({ users: [ADMIN, STAFF, STUDENT], teams: TEAMS });
});

describe('Users & teams screen', () => {
  it('lists users with their role and teams, and flags staff with no team', async () => {
    await render(<UsersScreen />);
    expect(await screen.findByText('Users & teams')).toBeOnTheScreen();
    expect(screen.getByText('admin@example.edu (you)')).toBeOnTheScreen();
    expect(screen.getByText('3 users')).toBeOnTheScreen();
    expect(
      screen.getByText('⚠ Not on any team yet, so this person sees no reports.'),
    ).toBeOnTheScreen();
  });

  it('puts a staff member on a team, offering only active teams', async () => {
    jest.mocked(addToTeam).mockResolvedValue({ ...STAFF, team_ids: ['t-it'] });
    await render(<UsersScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Edit staff@example.edu' }));
    expect(screen.queryByRole('radio', { name: 'Old team' })).toBeNull();
    await fireEvent.press(screen.getByRole('radio', { name: 'IT (example)' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Add to this team' }));

    expect(addToTeam).toHaveBeenCalledWith('u-staff', 't-it');
    expect(await screen.findByText('✓ Added to IT (example).')).toBeOnTheScreen();
    expect(screen.getByText('Teams: IT (example)')).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: 'Remove from IT (example)' })).toBeOnTheScreen();
  });

  it('removes a staff member from a team', async () => {
    jest.mocked(fetchUsersAndTeams).mockResolvedValue({
      users: [ADMIN, { ...STAFF, team_ids: ['t-fac'] }],
      teams: TEAMS,
    });
    jest.mocked(removeFromTeam).mockResolvedValue();
    await render(<UsersScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Edit staff@example.edu' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Remove from Facilities (example)' }));
    expect(removeFromTeam).toHaveBeenCalledWith('u-staff', 't-fac');
    expect(await screen.findByText('✓ Removed from Facilities (example).')).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: 'Remove from Facilities (example)' })).toBeNull();
  });

  it('makes a student staff, and only then offers teams', async () => {
    jest.mocked(setRole).mockResolvedValue({ ...STUDENT, role: 'staff' });
    await render(<UsersScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Edit student@example.edu' }));
    expect(
      screen.getByText('Only campus staff can be on teams. Make this person staff first.'),
    ).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: 'Save role' })).toBeDisabled();

    await fireEvent.press(screen.getByRole('radio', { name: 'Campus staff' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Save role' }));
    expect(setRole).toHaveBeenCalledWith('u-student', 'staff');
    expect(await screen.findByText('✓ Role set to Campus staff.')).toBeOnTheScreen();
    expect(screen.getByRole('radio', { name: 'IT (example)' })).toBeOnTheScreen();
  });

  it('warns that demoting staff removes their teams', async () => {
    jest.mocked(fetchUsersAndTeams).mockResolvedValue({
      users: [ADMIN, { ...STAFF, team_ids: ['t-fac'] }],
      teams: TEAMS,
    });
    await render(<UsersScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Edit staff@example.edu' }));
    await fireEvent.press(screen.getByRole('radio', { name: 'Student' }));
    expect(screen.getByText('⚠ This also removes them from all their teams.')).toBeOnTheScreen();
  });

  it('does not offer changing your own role', async () => {
    await render(<UsersScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Edit admin@example.edu' }));
    expect(screen.getByText(/can't change your own role/)).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: 'Save role' })).toBeNull();
  });

  it('shows the backend reason when a change is refused', async () => {
    jest
      .mocked(addToTeam)
      .mockRejectedValue(new ApiError(409, 'Only staff can be added to a team'));
    await render(<UsersScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Edit staff@example.edu' }));
    await fireEvent.press(screen.getByRole('radio', { name: 'IT (example)' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Add to this team' }));
    expect(await screen.findByText('Only staff can be added to a team')).toBeOnTheScreen();
  });

  it('finds users by email', async () => {
    await render(<UsersScreen />);
    await fireEvent.changeText(await screen.findByLabelText('Find by email'), 'STAFF@');
    expect(screen.getByText('1 user')).toBeOnTheScreen();
    expect(screen.queryByText('student@example.edu')).toBeNull();
  });

  it('offers a retry when users cannot be loaded', async () => {
    jest.mocked(fetchUsersAndTeams).mockRejectedValueOnce(new Error('offline'));
    await render(<UsersScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Users & teams')).toBeOnTheScreen();
  });

  it('matches search case-insensitively and treats an empty search as all', () => {
    expect(matchesSearch(STAFF, '')).toBe(true);
    expect(matchesSearch(STAFF, 'Staff@EXAMPLE')).toBe(true);
    expect(matchesSearch({ ...STAFF, email: null }, 'x')).toBe(false);
  });
});

describe('Staff Home names their teams (LS-26)', () => {
  const base = { id: 's-1', email: null, role: 'staff' as const, team_ids: [] };

  it('lists the teams, marking inactive ones', () => {
    expect(
      teamsLine({
        ...base,
        teams: [
          { id: 't-1', name: 'IT (example)', is_active: true },
          { id: 't-2', name: 'Old desk', is_active: false },
        ],
      }),
    ).toBe('Your teams: IT (example), Old desk (inactive)');
  });

  it('explains an empty queue when the person is on no team', () => {
    expect(teamsLine({ ...base, teams: [] })).toMatch(/not on any team yet/);
    expect(teamsLine(base)).toMatch(/Ask an administrator/);
  });
});
