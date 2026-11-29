import { useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Text, View } from 'react-native';

import {
  type Analytics,
  type Count,
  fetchAnalytics,
  fetchFilterOptions,
  type Filters,
  formatDuration,
  type Option,
  type Period,
  periodLabel,
  type Range,
} from '@/admin/analytics';
import { Button } from '@/components/Button';
import { ChoiceList } from '@/components/ChoiceList';
import { colors } from '@/theme';

type LoadState = { status: 'loading' } | { status: 'ready'; data: Analytics } | { status: 'error' };

const RANGES: { value: Range; label: string }[] = [
  { value: '7', label: 'Last 7 days' },
  { value: '30', label: 'Last 30 days' },
  { value: '90', label: 'Last 90 days' },
  { value: 'all', label: 'All time' },
];
const PERIODS: { value: Period; label: string }[] = [
  { value: 'day', label: 'Day' },
  { value: 'week', label: 'Week' },
  { value: 'month', label: 'Month' },
];
const ALL = 'all';

/** Report trends for administrators (LS-23; US-12). Counts only, no forecasts. */
export default function AnalyticsScreen() {
  const [filters, setFilters] = useState<Filters>({
    range: '30',
    period: 'week',
    categoryId: null,
    locationId: null,
  });
  const [state, setState] = useState<LoadState>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const [options, setOptions] = useState<{ categories: Option[]; locations: Option[] } | null>(
    null,
  );

  useEffect(() => {
    let active = true;
    fetchFilterOptions()
      .then((loaded) => {
        if (active) setOptions(loaded);
      })
      .catch(() => {
        // The figures still load; only the category/location filters are missing.
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    fetchAnalytics(filters)
      .then((data) => {
        if (active) setState({ status: 'ready', data });
      })
      .catch(() => {
        if (active) setState({ status: 'error' });
      });
    return () => {
      active = false;
    };
  }, [filters, attempt]);

  function update(change: Partial<Filters>) {
    setState({ status: 'loading' });
    setFilters((current) => ({ ...current, ...change }));
  }

  return (
    <ScrollView contentContainerStyle={styles.content} style={styles.scroll}>
      <Text accessibilityRole="header" style={styles.title}>
        Report trends
      </Text>
      <Text style={styles.body}>
        Counts of submitted reports, from the saved report records. Dates are in UTC.
      </Text>

      <ChoiceList
        label="Submitted in"
        onSelect={(value) => update({ range: value as Range })}
        options={RANGES}
        selected={filters.range}
      />
      <ChoiceList
        label="Group over time by"
        onSelect={(value) => update({ period: value as Period })}
        options={PERIODS}
        selected={filters.period}
      />
      {options ? (
        <>
          <ChoiceList
            label="Category"
            onSelect={(value) => update({ categoryId: value === ALL ? null : value })}
            options={[
              { value: ALL, label: 'All categories' },
              ...options.categories.map((c) => ({ value: c.id, label: c.name })),
            ]}
            selected={filters.categoryId ?? ALL}
          />
          <ChoiceList
            label="Location"
            onSelect={(value) => update({ locationId: value === ALL ? null : value })}
            options={[
              { value: ALL, label: 'All locations' },
              ...options.locations.map((l) => ({ value: l.id, label: l.name })),
            ]}
            selected={filters.locationId ?? ALL}
          />
        </>
      ) : null}

      {state.status === 'loading' ? (
        <View style={styles.row}>
          <ActivityIndicator color={colors.primary} />
          <Text style={styles.body}>Counting reports…</Text>
        </View>
      ) : null}

      {state.status === 'error' ? (
        <View accessibilityRole="alert" style={styles.error}>
          <Text style={styles.errorText}>
            The report trends could not be loaded. Check your connection and try again.
          </Text>
          <View style={styles.gap}>
            <Button
              label="Try again"
              onPress={() => {
                setState({ status: 'loading' });
                setAttempt((count) => count + 1);
              }}
              variant="secondary"
            />
          </View>
        </View>
      ) : null}

      {state.status === 'ready' ? <Figures data={state.data} /> : null}
    </ScrollView>
  );
}

function Figures({ data }: { data: Analytics }) {
  const { resolution } = data;
  return (
    <View accessibilityLiveRegion="polite">
      <View style={styles.totalBox}>
        <Text style={styles.total}>{data.total}</Text>
        <Text style={styles.body}>
          {data.total === 1 ? 'report' : 'reports'} match these filters
        </Text>
      </View>

      <Text accessibilityRole="header" style={styles.heading}>
        Resolution time
      </Text>
      <Text style={styles.meta}>
        From submission to the first time staff marked it resolved. Reopening does not change it.
      </Text>
      {resolution.resolved_count === 0 ? (
        <Text style={styles.body}>No reports here have been resolved yet.</Text>
      ) : (
        <View style={styles.statGrid}>
          <Stat label="Resolved" value={String(resolution.resolved_count)} />
          <Stat label="Average" value={formatDuration(resolution.average_hours)} />
          <Stat label="Median" value={formatDuration(resolution.median_hours)} />
          <Stat label="Fastest" value={formatDuration(resolution.fastest_hours)} />
          <Stat label="Slowest" value={formatDuration(resolution.slowest_hours)} />
        </View>
      )}
      <Text style={styles.body}>Reopened by the student at least once: {data.reopened_count}</Text>

      <Breakdown items={data.by_status} title="By status" />
      <Breakdown items={data.by_category} title="By category" />
      <Breakdown items={data.by_location} title="By location" />
      <Breakdown
        items={data.by_period.map((p) => ({
          key: p.period_start,
          label: periodLabel(p.period_start, data.period),
          count: p.count,
        }))}
        title="Over time"
      />
    </View>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <View accessible accessibilityLabel={`${label}: ${value}`} style={styles.stat}>
      <Text style={styles.statValue}>{value}</Text>
      <Text style={styles.meta}>{label}</Text>
    </View>
  );
}

/** A list of counts with bars. The number is always written; the bar only repeats it. */
function Breakdown({ title, items }: { title: string; items: Count[] }) {
  const max = Math.max(1, ...items.map((item) => item.count));
  return (
    <View>
      <Text accessibilityRole="header" style={styles.heading}>
        {title}
      </Text>
      {items.length === 0 ? <Text style={styles.body}>No reports.</Text> : null}
      {items.map((item) => (
        <View
          key={item.key ?? item.label}
          accessible
          accessibilityLabel={`${item.label}: ${item.count}`}
          style={styles.barRow}
        >
          <View style={styles.barText}>
            <Text style={styles.barLabel}>{item.label}</Text>
            <Text style={styles.barCount}>{item.count}</Text>
          </View>
          <View style={styles.barTrack}>
            <View style={[styles.bar, { width: `${(item.count / max) * 100}%` }]} />
          </View>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  scroll: { flex: 1, backgroundColor: colors.background },
  content: { padding: 24, width: '100%', maxWidth: 640, alignSelf: 'center' },
  title: { fontSize: 24, fontWeight: '700', color: colors.text },
  heading: { marginTop: 24, fontSize: 18, fontWeight: '700', color: colors.text },
  body: { marginTop: 6, fontSize: 15, lineHeight: 21, color: colors.textMuted },
  meta: { marginTop: 4, fontSize: 14, lineHeight: 20, color: colors.textMuted },
  row: { marginTop: 16, flexDirection: 'row', alignItems: 'center', gap: 8 },
  gap: { marginTop: 12 },
  totalBox: {
    marginTop: 20,
    padding: 14,
    borderRadius: 10,
    borderWidth: 2,
    borderColor: colors.primary,
    backgroundColor: colors.surface,
  },
  total: { fontSize: 34, fontWeight: '700', color: colors.text },
  statGrid: { marginTop: 10, flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  stat: {
    minWidth: 96,
    padding: 10,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
  },
  statValue: { fontSize: 20, fontWeight: '700', color: colors.text },
  barRow: { marginTop: 10 },
  barText: { flexDirection: 'row', justifyContent: 'space-between', gap: 8 },
  barLabel: { flexShrink: 1, fontSize: 15, color: colors.text },
  barCount: { fontSize: 15, fontWeight: '700', color: colors.text },
  barTrack: {
    marginTop: 4,
    height: 10,
    borderRadius: 5,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    overflow: 'hidden',
  },
  bar: { height: '100%', backgroundColor: colors.primary },
  error: {
    marginTop: 16,
    padding: 12,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: colors.error,
    backgroundColor: colors.errorBackground,
  },
  errorText: { fontSize: 15, lineHeight: 21, color: colors.error },
});
