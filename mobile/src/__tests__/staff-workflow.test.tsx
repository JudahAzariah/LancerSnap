import { fireEvent, render, screen } from '@testing-library/react-native';
import { router, useLocalSearchParams } from 'expo-router';

import ReportDetailsScreen from '@/app/(app)/reports/[id]';
import { type Role, useProfile } from '@/auth/ProfileProvider';
import { ApiError } from '@/lib/api';
import { fetchAnalysis, fetchPhotoUrl, fetchReport, type ReportDetails } from '@/report/tracking';
import { fetchDuplicates } from '@/staff/reportActions';
import {
  describeChange,
  fetchTeams,
  fetchWorkflow,
  updateAssignee,
  updateStatus,
  updateTeam,
  type Workflow,
} from '@/staff/workflow';

jest.mock('expo-router', () => {
  const { useEffect } = jest.requireActual('react');
  return {
    router: { push: jest.fn(), replace: jest.fn() },
    useLocalSearchParams: jest.fn(),
    useFocusEffect: (effect: () => void) => useEffect(effect, [effect]),
  };
});
jest.mock('@/lib/supabase', () => ({ supabase: null }));
jest.mock('@/report/tracking', () => ({
  fetchReport: jest.fn(),
  fetchPhotoUrl: jest.fn(),
  fetchAnalysis: jest.fn(),
}));
jest.mock('@/staff/reportActions', () => ({
  ...jest.requireActual('@/staff/reportActions'),
  fetchCategories: jest.fn(() => Promise.resolve([])),
  fetchDuplicates: jest.fn(),
}));
jest.mock('@/staff/workflow', () => ({
  ...jest.requireActual('@/staff/workflow'),
  fetchWorkflow: jest.fn(),
  updateStatus: jest.fn(),
  updateAssignee: jest.fn(),
  updateTeam: jest.fn(),
  fetchTeams: jest.fn(),
}));
jest.mock('@/auth/ProfileProvider', () => ({ useProfile: jest.fn() }));

function signedInAs(role: Role, id = 'me') {
  jest.mocked(useProfile).mockReturnValue({
    status: 'ready',
    profile: { id, email: null, role, team_ids: [] },
    retry: jest.fn(),
  });
}

const REPORT: ReportDetails = {
  id: 'r-1',
  reference_code: 'RPT-000004',
  status: 'assigned',
  location: { id: 'l-1', name: 'Library', location_type: 'building' },
  created_at: '2026-11-28T10:00:00Z',
  updated_at: '2026-11-28T10:00:00Z',
  note: 'Light out',
  media_id: null,
  resolution: null,
  can_reopen: false,
  category: null,
  history: [
    {
      from_status: null,
      to_status: 'submitted',
      note: null,
      created_at: '2026-11-28T10:00:00Z',
    },
  ],
};

const WORKFLOW: Workflow = {
  status: 'assigned',
  team: { id: 't-a', name: 'Facilities (example, unverified)' },
  assignee: null,
  in_manual_review: false,
  next_statuses: ['in_progress'],
  can_change_assignment: true,
  team_members: [
    { id: 'me', name: 'Sam' },
    { id: 'other', name: 'Riley' },
  ],
  history: [],
  student_updates: [],
};

const getWorkflow = jest.mocked(fetchWorkflow);

beforeEach(() => {
  jest.clearAllMocks();
  jest.mocked(useLocalSearchParams).mockReturnValue({ id: 'r-1' });
  jest.mocked(fetchPhotoUrl).mockResolvedValue('https://storage.test/p.jpg');
  jest.mocked(fetchAnalysis).mockResolvedValue(null);
  jest.mocked(fetchDuplicates).mockResolvedValue([]);
  jest.mocked(fetchReport).mockResolvedValue(REPORT);
  getWorkflow.mockResolvedValue(WORKFLOW);
  signedInAs('staff');
});

describe('Staff assignment and status controls', () => {
  it('shows the team, who handles it, and only the allowed status change', async () => {
    await render(<ReportDetailsScreen />);
    expect(await screen.findByText('Handling (staff only)')).toBeOnTheScreen();
    expect(screen.getByText('Facilities (example, unverified)')).toBeOnTheScreen();
    expect(screen.getByText('Nobody yet')).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: 'Start work (In progress)' })).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: 'Mark as resolved' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Close the report' })).toBeNull();
  });

  it('lets staff accept the report', async () => {
    jest.mocked(updateAssignee).mockResolvedValue({
      ...WORKFLOW,
      assignee: { id: 'me', name: 'Sam' },
      history: [
        {
          from_team: 'Facilities (example, unverified)',
          to_team: 'Facilities (example, unverified)',
          from_assignee: null,
          to_assignee: 'Sam',
          actor: 'Sam',
          note: null,
          created_at: '2026-11-28T10:05:00Z',
        },
      ],
    });
    await render(<ReportDetailsScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Accept (assign to me)' }));
    expect(updateAssignee).toHaveBeenCalledWith('r-1', 'me');
    expect(await screen.findByText('Sam (you)')).toBeOnTheScreen();
    expect(screen.getByText('Accepted by Sam')).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: 'Accept (assign to me)' })).toBeNull();
  });

  it('assigns the report to another team member', async () => {
    jest.mocked(updateAssignee).mockResolvedValue({
      ...WORKFLOW,
      assignee: { id: 'other', name: 'Riley' },
    });
    await render(<ReportDetailsScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Assign to a team member' }));
    await fireEvent.press(screen.getByRole('radio', { name: 'Riley' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Save assignment' }));
    expect(updateAssignee).toHaveBeenCalledWith('r-1', 'other');
    expect(await screen.findByText('Riley')).toBeOnTheScreen();
  });

  it('changes the status with a note for the student and reloads the report', async () => {
    const inProgress: Workflow = {
      ...WORKFLOW,
      status: 'in_progress',
      next_statuses: ['resolved'],
    };
    jest.mocked(updateStatus).mockImplementation(async () => {
      getWorkflow.mockResolvedValue(inProgress); // what the backend now stores
      return inProgress;
    });
    await render(<ReportDetailsScreen />);
    await fireEvent.changeText(
      await screen.findByLabelText('Note for the student (optional)'),
      '  A technician is on the way. ',
    );
    expect(
      screen.getByText('The student will see this note in their status history.'),
    ).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: 'Start work (In progress)' }));
    expect(updateStatus).toHaveBeenCalledWith('r-1', 'in_progress', 'A technician is on the way.');
    expect(await screen.findByRole('button', { name: 'Mark as resolved' })).toBeOnTheScreen();
    expect(fetchReport).toHaveBeenCalledTimes(2);
  });

  it('shows the reason when the backend refuses a change', async () => {
    jest
      .mocked(updateStatus)
      .mockRejectedValue(
        new ApiError(409, 'That status change is not allowed for this report right now.'),
      );
    await render(<ReportDetailsScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Start work (In progress)' }));
    expect(
      await screen.findByText('That status change is not allowed for this report right now.'),
    ).toBeOnTheScreen();
  });

  it('offers closing only after the report is resolved', async () => {
    getWorkflow.mockResolvedValue({
      ...WORKFLOW,
      status: 'resolved',
      next_statuses: ['closed'],
      can_change_assignment: false,
    });
    await render(<ReportDetailsScreen />);
    expect(await screen.findByRole('button', { name: 'Close the report' })).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: 'Send to another team' })).toBeNull();
  });

  it('says a closed report is final and offers no changes', async () => {
    getWorkflow.mockResolvedValue({
      ...WORKFLOW,
      status: 'closed',
      next_statuses: [],
      can_change_assignment: false,
    });
    await render(<ReportDetailsScreen />);
    expect(
      await screen.findByText('This report is closed. Its status can no longer change.'),
    ).toBeOnTheScreen();
    expect(screen.queryByLabelText('Note for the student (optional)')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Accept (assign to me)' })).toBeNull();
  });

  it('points to manual review for a report still waiting there', async () => {
    getWorkflow.mockResolvedValue({
      ...WORKFLOW,
      in_manual_review: true,
      next_statuses: [],
      can_change_assignment: false,
    });
    await render(<ReportDetailsScreen />);
    expect(await screen.findByText(/waiting in manual review/)).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: 'Start work (In progress)' })).toBeNull();
  });

  it('sends the report to another team with a staff-only reason', async () => {
    jest.mocked(fetchTeams).mockResolvedValue([
      { id: 't-a', name: 'Facilities (example, unverified)' },
      { id: 't-it', name: 'IT / Technology Support (example, unverified)' },
    ]);
    jest.mocked(updateTeam).mockResolvedValue({ status: 'assigned' });
    await render(<ReportDetailsScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Send to another team' }));
    // The current team is not offered.
    await screen.findByRole('radio', {
      name: 'IT / Technology Support (example, unverified)',
    });
    expect(screen.queryByRole('radio', { name: 'Facilities (example, unverified)' })).toBeNull();

    await fireEvent.press(
      screen.getByRole('radio', {
        name: 'IT / Technology Support (example, unverified)',
      }),
    );
    await fireEvent.changeText(
      screen.getByLabelText('Reason (optional, staff only)'),
      'It is a projector.',
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Send to this team' }));

    expect(updateTeam).toHaveBeenCalledWith('r-1', 't-it', 'It is a projector.');
    expect(
      await screen.findByText(
        "Sent to IT / Technology Support (example, unverified). It is now in that team's queue.",
      ),
    ).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: 'Back to the staff queue' }));
    expect(router.replace).toHaveBeenCalledWith('/staff');
  });

  it('shows students none of these controls', async () => {
    signedInAs('student');
    await render(<ReportDetailsScreen />);
    await screen.findByText('RPT-000004');
    expect(screen.queryByText('Handling (staff only)')).toBeNull();
    expect(getWorkflow).not.toHaveBeenCalled();
  });
});

describe('Updates sent to the student', () => {
  it('shows whether each update was delivered, in words', async () => {
    getWorkflow.mockResolvedValue({
      ...WORKFLOW,
      student_updates: [
        {
          to_status: 'assigned',
          channel: 'in_app',
          delivery_state: 'sent',
          failure_reason: null,
          created_at: '2026-11-28T10:01:00Z',
          attempted_at: '2026-11-28T10:01:01Z',
        },
        {
          to_status: 'in_progress',
          channel: 'in_app',
          delivery_state: 'failed',
          failure_reason: 'provider unreachable',
          created_at: '2026-11-28T11:00:00Z',
          attempted_at: '2026-11-28T11:00:01Z',
        },
      ],
    });
    await render(<ReportDetailsScreen />);
    expect(await screen.findByText('Updates sent to the student')).toBeOnTheScreen();
    expect(screen.getByText('✓ Delivered in the app')).toBeOnTheScreen();
    expect(screen.getByText('✕ Not delivered: provider unreachable')).toBeOnTheScreen();
    expect(
      screen.getByText(
        'If an update was not delivered, the student still sees the status in their report.',
      ),
    ).toBeOnTheScreen();
  });
});

describe('describeChange', () => {
  const base = {
    from_team: 'A',
    to_team: 'A',
    from_assignee: null,
    to_assignee: null,
    actor: null,
    note: null,
    created_at: '2026-11-28T10:00:00Z',
  };

  it('puts each kind of change in plain words', () => {
    expect(describeChange({ ...base, to_assignee: 'Sam', actor: 'Sam' })).toBe('Accepted by Sam');
    expect(describeChange({ ...base, to_assignee: 'Riley', actor: 'Sam' })).toBe(
      'Assigned to Riley by Sam',
    );
    expect(describeChange({ ...base, from_assignee: 'Riley', actor: 'Sam' })).toBe(
      'No longer assigned to Riley by Sam',
    );
    expect(describeChange({ ...base, to_team: 'B', actor: 'Sam' })).toBe('Sent from A to B by Sam');
  });
});
