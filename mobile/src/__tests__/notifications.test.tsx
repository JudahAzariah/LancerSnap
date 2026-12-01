import { fireEvent, render, screen } from '@testing-library/react-native';
import { router } from 'expo-router';

import HomeScreen from '@/app/(app)/index';
import NotificationsScreen from '@/app/(app)/notifications';
import { useAuth } from '@/auth/AuthProvider';
import { type Role, useProfile } from '@/auth/ProfileProvider';
import {
  type AppNotification,
  fetchNotifications,
  fetchUnreadCount,
  markAllRead,
  markRead,
  notificationsButtonLabel,
} from '@/notifications/api';

jest.mock('expo-router', () => {
  const { useEffect } = jest.requireActual('react');
  return {
    router: { push: jest.fn() },
    useFocusEffect: (effect: () => void) => useEffect(effect, [effect]),
  };
});
jest.mock('react-native-safe-area-context', () => {
  const { View } = jest.requireActual('react-native');
  return { SafeAreaView: View };
});
jest.mock('@/lib/supabase', () => ({ supabase: null }));
jest.mock('@/auth/AuthProvider', () => ({ useAuth: jest.fn() }));
jest.mock('@/auth/ProfileProvider', () => ({
  ...jest.requireActual('@/auth/ProfileProvider'),
  useProfile: jest.fn(),
}));
jest.mock('@/notifications/api', () => ({
  ...jest.requireActual('@/notifications/api'),
  fetchNotifications: jest.fn(),
  fetchUnreadCount: jest.fn(),
  markRead: jest.fn(),
  markAllRead: jest.fn(),
}));

function signedInAs(role: Role) {
  jest.mocked(useProfile).mockReturnValue({
    status: 'ready',
    profile: { id: 'u-1', email: null, role, team_ids: [] },
    retry: jest.fn(),
  });
}

const NEW: AppNotification = {
  id: 'n-2',
  report_id: 'r-1',
  reference_code: 'RPT-000004',
  to_status: 'in_progress',
  note: 'A technician is on the way.',
  created_at: '2026-11-29T10:00:00Z',
  read: false,
};
const OLD: AppNotification = {
  id: 'n-1',
  report_id: 'r-1',
  reference_code: 'RPT-000004',
  to_status: 'assigned',
  note: null,
  created_at: '2026-11-29T09:00:00Z',
  read: true,
};

beforeEach(() => {
  jest.clearAllMocks();
  jest.mocked(useAuth).mockReturnValue({
    session: { user: { email: 'student@example.edu' } },
    signOut: jest.fn(),
  } as unknown as ReturnType<typeof useAuth>);
  jest.mocked(fetchNotifications).mockResolvedValue([NEW, OLD]);
  jest.mocked(fetchUnreadCount).mockResolvedValue(1);
  jest.mocked(markRead).mockResolvedValue({ read: true });
  jest.mocked(markAllRead).mockResolvedValue({ count: 0 });
  signedInAs('student');
});

describe('Home', () => {
  it('shows students how many notifications are new', async () => {
    await render(<HomeScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Notifications (1 new)' }));
    expect(router.push).toHaveBeenCalledWith('/notifications');
  });

  it('still offers notifications when the count cannot be loaded', async () => {
    jest.mocked(fetchUnreadCount).mockRejectedValue(new Error('offline'));
    await render(<HomeScreen />);
    expect(await screen.findByRole('button', { name: 'Notifications' })).toBeOnTheScreen();
  });

  it('tells staff which teams they are on', async () => {
    jest.mocked(useProfile).mockReturnValue({
      status: 'ready',
      profile: {
        id: 's-1',
        email: null,
        role: 'staff',
        team_ids: ['t-1'],
        teams: [{ id: 't-1', name: 'IT (example)', is_active: true }],
      },
      retry: jest.fn(),
    });
    await render(<HomeScreen />);
    expect(await screen.findByText('Your teams: IT (example)')).toBeOnTheScreen();
  });

  it('does not show staff the student notifications', async () => {
    signedInAs('staff');
    await render(<HomeScreen />);
    await screen.findByRole('button', { name: 'Staff queue' });
    expect(screen.queryByRole('button', { name: /^Notifications/ })).toBeNull();
    expect(fetchUnreadCount).not.toHaveBeenCalled();
  });

  it('labels the count in words', () => {
    expect(notificationsButtonLabel(null)).toBe('Notifications');
    expect(notificationsButtonLabel(0)).toBe('Notifications');
    expect(notificationsButtonLabel(3)).toBe('Notifications (3 new)');
  });
});

describe('Notifications screen', () => {
  it('lists updates newest first, marks new ones in words, and shows the staff note', async () => {
    await render(<NotificationsScreen />);
    expect(await screen.findByText('RPT-000004 is now In progress')).toBeOnTheScreen();
    expect(screen.getByText('RPT-000004 is now Assigned')).toBeOnTheScreen();
    expect(screen.getAllByText('● New')).toHaveLength(1);
    expect(screen.getByText('Campus staff are working on the issue.')).toBeOnTheScreen();
    expect(
      screen.getByText('Note from campus staff: A technician is on the way.'),
    ).toBeOnTheScreen();
    expect(screen.getByText('1 new. Pull down to refresh.')).toBeOnTheScreen();
  });

  it('opens the report and marks the notification as read', async () => {
    await render(<NotificationsScreen />);
    await fireEvent.press(
      await screen.findByRole('button', { name: /^New\. RPT-000004 is now In progress/ }),
    );
    expect(markRead).toHaveBeenCalledWith('n-2');
    expect(router.push).toHaveBeenCalledWith({ pathname: '/reports/[id]', params: { id: 'r-1' } });
  });

  it('still opens the report when marking it read fails', async () => {
    jest.mocked(markRead).mockRejectedValue(new Error('offline'));
    await render(<NotificationsScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: /^New\. RPT-000004/ }));
    expect(router.push).toHaveBeenCalled();
  });

  it('marks all as read', async () => {
    await render(<NotificationsScreen />);
    jest.mocked(fetchNotifications).mockResolvedValue([{ ...NEW, read: true }, OLD]);
    await fireEvent.press(await screen.findByRole('button', { name: 'Mark all as read' }));
    expect(markAllRead).toHaveBeenCalled();
    expect(
      await screen.findByText('No new notifications. Pull down to refresh.'),
    ).toBeOnTheScreen();
    expect(screen.queryByText('● New')).toBeNull();
  });

  it('explains when there are none yet', async () => {
    jest.mocked(fetchNotifications).mockResolvedValue([]);
    await render(<NotificationsScreen />);
    expect(await screen.findByText('No notifications yet')).toBeOnTheScreen();
  });

  it('points to My reports when notifications cannot be loaded', async () => {
    jest.mocked(fetchNotifications).mockRejectedValue(new Error('offline'));
    await render(<NotificationsScreen />);
    expect(await screen.findByText(/still in My reports/)).toBeOnTheScreen();
  });
});
