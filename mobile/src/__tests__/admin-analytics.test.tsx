import { fireEvent, render, screen } from '@testing-library/react-native';

import {
  type Analytics,
  analyticsQuery,
  fetchAnalytics,
  fetchFilterOptions,
  formatDuration,
  periodLabel,
} from '@/admin/analytics';
import AnalyticsScreen from '@/app/(app)/admin/analytics';

jest.mock('@/lib/supabase', () => ({ supabase: null }));
jest.mock('@/admin/analytics', () => ({
  ...jest.requireActual('@/admin/analytics'),
  fetchAnalytics: jest.fn(),
  fetchFilterOptions: jest.fn(),
}));

const DATA: Analytics = {
  total: 5,
  by_status: [
    { key: 'submitted', label: 'Submitted', count: 1 },
    { key: 'assigned', label: 'Assigned', count: 0 },
    { key: 'in_progress', label: 'In progress', count: 1 },
    { key: 'resolved', label: 'Resolved', count: 2 },
    { key: 'reopened', label: 'Reopened', count: 0 },
    { key: 'closed', label: 'Closed', count: 1 },
  ],
  by_category: [
    { key: 'c-light', label: 'Lighting', count: 2 },
    { key: null, label: 'No category yet', count: 1 },
  ],
  by_location: [{ key: 'l-lib', label: 'Library', count: 3 }],
  period: 'week',
  by_period: [{ period_start: '2026-11-02', count: 2 }],
  resolution: {
    resolved_count: 3,
    average_hours: 6,
    median_hours: 6,
    fastest_hours: 2,
    slowest_hours: 50,
  },
  reopened_count: 1,
};

const getAnalytics = jest.mocked(fetchAnalytics);

beforeEach(() => {
  jest.clearAllMocks();
  getAnalytics.mockResolvedValue(DATA);
  jest.mocked(fetchFilterOptions).mockResolvedValue({
    categories: [{ id: 'c-light', name: 'Lighting' }],
    locations: [{ id: 'l-lib', name: 'Library' }],
  });
});

describe('Report trends screen', () => {
  it('shows the total, resolution times, and every breakdown with written counts', async () => {
    await render(<AnalyticsScreen />);
    expect(await screen.findByText('reports match these filters')).toBeOnTheScreen();
    expect(screen.getByText('5')).toBeOnTheScreen();
    expect(screen.getByLabelText('Average: 6.0 h')).toBeOnTheScreen();
    expect(screen.getByLabelText('Slowest: 2.1 days')).toBeOnTheScreen();
    expect(screen.getByText('Reopened by the student at least once: 1')).toBeOnTheScreen();
    expect(screen.getByLabelText('Resolved: 2')).toBeOnTheScreen();
    expect(screen.getByLabelText('Assigned: 0')).toBeOnTheScreen();
    expect(screen.getByLabelText('No category yet: 1')).toBeOnTheScreen();
    expect(screen.getByLabelText('Library: 3')).toBeOnTheScreen();
    expect(screen.getByText(/^Week of /)).toBeOnTheScreen();
  });

  it('starts with the last 30 days grouped by week', async () => {
    await render(<AnalyticsScreen />);
    await screen.findByText('reports match these filters');
    expect(getAnalytics).toHaveBeenCalledWith({
      range: '30',
      period: 'week',
      categoryId: null,
      locationId: null,
    });
  });

  it('reloads with the chosen filters', async () => {
    await render(<AnalyticsScreen />);
    await fireEvent.press(await screen.findByRole('radio', { name: 'Lighting' }));
    await screen.findByText('reports match these filters');
    await fireEvent.press(screen.getByRole('radio', { name: 'Library' }));
    await screen.findByText('reports match these filters');
    await fireEvent.press(screen.getByRole('radio', { name: 'Month' }));
    await screen.findByText('reports match these filters');
    await fireEvent.press(screen.getByRole('radio', { name: 'All time' }));
    await screen.findByText('reports match these filters');
    expect(getAnalytics).toHaveBeenLastCalledWith({
      range: 'all',
      period: 'month',
      categoryId: 'c-light',
      locationId: 'l-lib',
    });

    await fireEvent.press(screen.getByRole('radio', { name: 'All categories' }));
    await screen.findByText('reports match these filters');
    expect(getAnalytics).toHaveBeenLastCalledWith(expect.objectContaining({ categoryId: null }));
  });

  it('says when nothing has been resolved', async () => {
    getAnalytics.mockResolvedValue({
      ...DATA,
      resolution: {
        resolved_count: 0,
        average_hours: null,
        median_hours: null,
        fastest_hours: null,
        slowest_hours: null,
      },
    });
    await render(<AnalyticsScreen />);
    expect(await screen.findByText('No reports here have been resolved yet.')).toBeOnTheScreen();
  });

  it('offers a retry when the figures cannot be loaded', async () => {
    getAnalytics.mockRejectedValueOnce(new Error('offline'));
    await render(<AnalyticsScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('reports match these filters')).toBeOnTheScreen();
  });

  it('still shows the figures when the filter lists cannot be loaded', async () => {
    jest.mocked(fetchFilterOptions).mockRejectedValue(new Error('offline'));
    await render(<AnalyticsScreen />);
    expect(await screen.findByText('reports match these filters')).toBeOnTheScreen();
    expect(screen.queryByRole('radio', { name: 'All categories' })).toBeNull();
  });
});

describe('analytics helpers', () => {
  const now = new Date('2026-11-29T15:00:00Z');

  it('builds the query: inclusive UTC days, and no dates for all time', () => {
    expect(
      analyticsQuery({ range: '7', period: 'day', categoryId: 'c-1', locationId: null }, now),
    ).toBe('period=day&from=2026-11-23&to=2026-11-29&category_id=c-1');
    expect(
      analyticsQuery({ range: 'all', period: 'month', categoryId: null, locationId: 'l-1' }, now),
    ).toBe('period=month&location_id=l-1');
  });

  it('formats durations and periods', () => {
    expect(formatDuration(null)).toBe('—');
    expect(formatDuration(2)).toBe('2.0 h');
    expect(formatDuration(72)).toBe('3.0 days');
    expect(periodLabel('2026-11-02', 'week')).toMatch(/^Week of /);
    expect(periodLabel('2026-11-01', 'month')).toMatch(/2026/);
  });
});
