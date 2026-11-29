import { fireEvent, render, screen } from '@testing-library/react-native';
import { useLocalSearchParams } from 'expo-router';

import ReportDetailsScreen from '@/app/(app)/reports/[id]';
import { type Role, useProfile } from '@/auth/ProfileProvider';
import { ApiError } from '@/lib/api';
import { fetchPhotoUrl, fetchReport, type ReportDetails, reopenReport } from '@/report/tracking';
import { fetchDuplicates } from '@/staff/reportActions';
import { fetchWorkflow, updateStatus, type Workflow } from '@/staff/workflow';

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
  ...jest.requireActual('@/report/tracking'),
  fetchReport: jest.fn(),
  fetchPhotoUrl: jest.fn(),
  fetchAnalysis: jest.fn(() => Promise.resolve(null)),
  reopenReport: jest.fn(),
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
}));
jest.mock('@/auth/ProfileProvider', () => ({ useProfile: jest.fn() }));

function signedInAs(role: Role) {
  jest.mocked(useProfile).mockReturnValue({
    status: 'ready',
    profile: { id: 'me', email: null, role, team_ids: [] },
    retry: jest.fn(),
  });
}

const RESOLVED: ReportDetails = {
  id: 'r-1',
  reference_code: 'RPT-000005',
  status: 'resolved',
  location: { id: 'l-1', name: 'Library', location_type: 'building' },
  created_at: '2026-11-29T10:00:00Z',
  updated_at: '2026-11-29T12:00:00Z',
  note: 'Light out',
  media_id: null,
  category: null,
  history: [
    { from_status: null, to_status: 'submitted', note: null, created_at: '2026-11-29T10:00:00Z' },
    {
      from_status: 'in_progress',
      to_status: 'resolved',
      note: 'Replaced the bulb.',
      created_at: '2026-11-29T12:00:00Z',
    },
  ],
  resolution: { note: 'Replaced the bulb.', resolved_at: '2026-11-29T12:00:00Z' },
  can_reopen: true,
};

const IN_PROGRESS: Workflow = {
  status: 'in_progress',
  team: { id: 't-a', name: 'Facilities (example, unverified)' },
  assignee: null,
  in_manual_review: false,
  next_statuses: ['resolved'],
  can_change_assignment: true,
  team_members: [],
  history: [],
  student_updates: [],
};

beforeEach(() => {
  jest.clearAllMocks();
  jest.mocked(useLocalSearchParams).mockReturnValue({ id: 'r-1' });
  jest.mocked(fetchPhotoUrl).mockResolvedValue('https://storage.test/p.jpg');
  jest.mocked(fetchDuplicates).mockResolvedValue([]);
  jest.mocked(fetchReport).mockResolvedValue(RESOLVED);
  jest.mocked(fetchWorkflow).mockResolvedValue(IN_PROGRESS);
  signedInAs('student');
});

describe('Student: resolution and reopening', () => {
  it('shows how the report was resolved', async () => {
    await render(<ReportDetailsScreen />);
    expect(await screen.findByText('How it was resolved')).toBeOnTheScreen();
    expect(screen.getAllByText('Replaced the bulb.').length).toBeGreaterThan(0);
    expect(screen.getByText('Is the problem still there?')).toBeOnTheScreen();
  });

  it('reopens the report with what is still wrong', async () => {
    const reopened: ReportDetails = {
      ...RESOLVED,
      status: 'reopened',
      resolution: null,
      can_reopen: false,
      history: [
        ...RESOLVED.history,
        {
          from_status: 'resolved',
          to_status: 'reopened',
          note: 'Still flickering.',
          created_at: '2026-11-29T13:00:00Z',
        },
      ],
    };
    jest.mocked(reopenReport).mockResolvedValue(reopened);
    await render(<ReportDetailsScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Reopen this report' }));
    await fireEvent.changeText(
      screen.getByLabelText('What is still wrong? (optional)'),
      '  Still flickering. ',
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Reopen report' }));

    expect(reopenReport).toHaveBeenCalledWith('r-1', 'Still flickering.');
    expect(await screen.findByText('Still flickering.')).toBeOnTheScreen();
    expect(screen.getAllByText('Reopened').length).toBeGreaterThan(0);
    expect(screen.queryByRole('button', { name: 'Reopen this report' })).toBeNull();
  });

  it('can reopen without a reason', async () => {
    jest
      .mocked(reopenReport)
      .mockResolvedValue({ ...RESOLVED, status: 'reopened', can_reopen: false });
    await render(<ReportDetailsScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Reopen this report' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Reopen report' }));
    expect(reopenReport).toHaveBeenCalledWith('r-1', null);
  });

  it('shows why a report could not be reopened', async () => {
    jest
      .mocked(reopenReport)
      .mockRejectedValue(new ApiError(409, 'Only a resolved report can be reopened.'));
    await render(<ReportDetailsScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Reopen this report' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Reopen report' }));
    expect(await screen.findByText('Only a resolved report can be reopened.')).toBeOnTheScreen();
  });

  it('explains that a closed report cannot be reopened', async () => {
    jest
      .mocked(fetchReport)
      .mockResolvedValue({ ...RESOLVED, status: 'closed', can_reopen: false });
    await render(<ReportDetailsScreen />);
    expect(await screen.findByText(/can no longer be reopened/)).toBeOnTheScreen();
    expect(screen.getByText('How it was resolved')).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: 'Reopen this report' })).toBeNull();
  });

  it('shows nothing extra before the report is resolved', async () => {
    jest.mocked(fetchReport).mockResolvedValue({
      ...RESOLVED,
      status: 'in_progress',
      resolution: null,
      can_reopen: false,
    });
    await render(<ReportDetailsScreen />);
    await screen.findByText('RPT-000005');
    expect(screen.queryByText('How it was resolved')).toBeNull();
    expect(screen.queryByText('Is the problem still there?')).toBeNull();
  });
});

describe('Staff: resolving needs a note', () => {
  beforeEach(() => {
    signedInAs('staff');
    jest.mocked(fetchReport).mockResolvedValue({
      ...RESOLVED,
      status: 'in_progress',
      resolution: null,
      can_reopen: false,
    });
  });

  it('only allows resolving once a resolution note is written', async () => {
    jest
      .mocked(updateStatus)
      .mockResolvedValue({ ...IN_PROGRESS, status: 'resolved', next_statuses: ['closed'] });
    await render(<ReportDetailsScreen />);
    const resolve = await screen.findByRole('button', { name: 'Mark as resolved' });
    expect(resolve).toBeDisabled();
    expect(
      screen.getByLabelText('Resolution note for the student (needed to resolve)'),
    ).toBeOnTheScreen();

    await fireEvent.changeText(
      screen.getByLabelText('Resolution note for the student (needed to resolve)'),
      'Replaced the bulb.',
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Mark as resolved' }));
    expect(updateStatus).toHaveBeenCalledWith('r-1', 'resolved', 'Replaced the bulb.');
  });

  it('does not offer staff the student reopen button', async () => {
    jest.mocked(fetchReport).mockResolvedValue(RESOLVED);
    jest
      .mocked(fetchWorkflow)
      .mockResolvedValue({ ...IN_PROGRESS, status: 'resolved', next_statuses: ['closed'] });
    await render(<ReportDetailsScreen />);
    expect(await screen.findByText('How it was resolved')).toBeOnTheScreen();
    // Even if the report allowed it, reopening is the student's action, not staff's.
    expect(screen.queryByRole('button', { name: 'Reopen this report' })).toBeNull();
  });
});
