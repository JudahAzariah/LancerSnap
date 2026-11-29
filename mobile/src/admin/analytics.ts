/**
 * Administrator report trends (LS-23; US-12). Figures are computed by the
 * backend from saved reports on every request. Descriptive only, no forecasts.
 */
import { apiFetch } from '@/lib/api';

export type Period = 'day' | 'week' | 'month';
export type Range = '7' | '30' | '90' | 'all';

export type Count = { key: string | null; label: string; count: number };

export type Analytics = {
  total: number;
  by_status: Count[];
  by_category: Count[];
  by_location: Count[];
  period: Period;
  by_period: { period_start: string; count: number }[];
  resolution: {
    resolved_count: number;
    average_hours: number | null;
    median_hours: number | null;
    fastest_hours: number | null;
    slowest_hours: number | null;
  };
  reopened_count: number;
};

export type Filters = {
  range: Range;
  period: Period;
  categoryId: string | null;
  locationId: string | null;
};

export type Option = { id: string; name: string };

/** YYYY-MM-DD in UTC, the same calendar the backend groups by. */
function utcDay(date: Date): string {
  return date.toISOString().slice(0, 10);
}

/** The query string for the filters. `now` is passed in for testing. */
export function analyticsQuery(filters: Filters, now: Date = new Date()): string {
  const params = new URLSearchParams({ period: filters.period });
  if (filters.range !== 'all') {
    const from = new Date(now.getTime() - (Number(filters.range) - 1) * 24 * 60 * 60 * 1000);
    params.set('from', utcDay(from));
    params.set('to', utcDay(now));
  }
  if (filters.categoryId) params.set('category_id', filters.categoryId);
  if (filters.locationId) params.set('location_id', filters.locationId);
  return params.toString();
}

export function fetchAnalytics(filters: Filters): Promise<Analytics> {
  return apiFetch<Analytics>(`/admin/analytics?${analyticsQuery(filters)}`);
}

/** Every category and location, including inactive ones, so old reports can be filtered. */
export async function fetchFilterOptions(): Promise<{ categories: Option[]; locations: Option[] }> {
  const [categories, locations] = await Promise.all([
    apiFetch<Option[]>('/admin/categories'),
    apiFetch<Option[]>('/admin/locations'),
  ]);
  return { categories, locations };
}

/** "2.5 h", "1.5 days" */
export function formatDuration(hours: number | null): string {
  if (hours === null) return '—';
  if (hours < 48) return `${hours.toFixed(1)} h`;
  return `${(hours / 24).toFixed(1)} days`;
}

/** The label for a period bucket, in UTC. */
export function periodLabel(periodStart: string, period: Period): string {
  const date = new Date(`${periodStart}T00:00:00Z`);
  if (period === 'month') {
    return date.toLocaleDateString(undefined, { month: 'long', year: 'numeric', timeZone: 'UTC' });
  }
  const day = date.toLocaleDateString(undefined, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  });
  return period === 'week' ? `Week of ${day}` : day;
}
