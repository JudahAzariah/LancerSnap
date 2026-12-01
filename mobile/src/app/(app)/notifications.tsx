import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import {
  ActivityIndicator,
  FlatList,
  Pressable,
  RefreshControl,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import { Button } from '@/components/Button';
import {
  type AppNotification,
  fetchNotifications,
  markAllRead,
  markRead,
  notificationBody,
  notificationTitle,
} from '@/notifications/api';
import { formatDateTime } from '@/report/status';
import { colors, elevation, radius } from '@/theme';

type LoadState =
  | { status: 'loading' }
  | { status: 'ready'; notifications: AppNotification[] }
  | { status: 'error' };

/** Notifications (LS-21; US-04, RC-12): updates about the student's own reports. */
export default function NotificationsScreen() {
  const [state, setState] = useState<LoadState>({ status: 'loading' });
  const [refreshing, setRefreshing] = useState(false);
  const [markError, setMarkError] = useState(false);

  const load = useCallback(async () => {
    try {
      setState({ status: 'ready', notifications: await fetchNotifications() });
    } catch {
      setState({ status: 'error' });
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load]),
  );

  async function refresh() {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  }

  function open(notification: AppNotification) {
    // Opening the report matters more than the read mark, so never wait for it.
    if (!notification.read) void markRead(notification.id).catch(() => undefined);
    router.push({ pathname: '/reports/[id]', params: { id: notification.report_id } });
  }

  async function readAll() {
    setMarkError(false);
    try {
      await markAllRead();
      await load();
    } catch {
      setMarkError(true);
    }
  }

  if (state.status === 'loading') {
    return (
      <View style={styles.centered}>
        <ActivityIndicator color={colors.primary} />
        <Text style={styles.body}>Loading your notifications…</Text>
      </View>
    );
  }

  if (state.status === 'error') {
    return (
      <View style={styles.centered}>
        <View accessibilityRole="alert" style={styles.error}>
          <Text style={styles.errorText}>
            Your notifications could not be loaded. Your reports and their status are still in My
            reports.
          </Text>
        </View>
        <View style={styles.gap}>
          <Button
            label="Try again"
            onPress={() => {
              setState({ status: 'loading' });
              void load();
            }}
            variant="secondary"
          />
        </View>
      </View>
    );
  }

  const unread = state.notifications.filter((n) => !n.read).length;
  return (
    <FlatList
      contentContainerStyle={styles.content}
      data={state.notifications}
      keyExtractor={(item) => item.id}
      ListEmptyComponent={
        <View>
          <Text style={styles.heading}>No notifications yet</Text>
          <Text style={styles.body}>
            When campus staff update one of your reports, you will see it here.
          </Text>
        </View>
      }
      ListHeaderComponent={
        state.notifications.length > 0 ? (
          <View>
            <Text accessibilityLiveRegion="polite" style={styles.body}>
              {unread === 0 ? 'No new notifications.' : `${unread} new.`} Pull down to refresh.
            </Text>
            {unread > 0 ? (
              <View style={styles.gap}>
                <Button
                  icon="checkmark-done-outline"
                  label="Mark all as read"
                  onPress={readAll}
                  variant="secondary"
                />
              </View>
            ) : null}
            {markError ? (
              <Text accessibilityRole="alert" style={styles.errorText}>
                They could not be marked as read. Try again.
              </Text>
            ) : null}
          </View>
        ) : undefined
      }
      refreshControl={<RefreshControl onRefresh={refresh} refreshing={refreshing} />}
      renderItem={({ item }) => (
        <Pressable
          accessibilityHint="Opens the report"
          accessibilityLabel={`${item.read ? '' : 'New. '}${notificationTitle(item)}. ${notificationBody(item)}${item.note ? ` Note from campus staff: ${item.note}` : ''} ${formatDateTime(item.created_at)}`}
          accessibilityRole="button"
          onPress={() => open(item)}
          style={({ pressed }) => [
            styles.card,
            !item.read && styles.unread,
            pressed && styles.pressed,
          ]}
        >
          {/* "New" is written out, not shown by color alone (RC-11). */}
          {item.read ? null : <Text style={styles.newTag}>● New</Text>}
          <Text style={styles.title}>{notificationTitle(item)}</Text>
          <Text style={styles.body}>{notificationBody(item)}</Text>
          {item.note ? <Text style={styles.note}>Note from campus staff: {item.note}</Text> : null}
          <Text style={styles.meta}>{formatDateTime(item.created_at)}</Text>
        </Pressable>
      )}
      style={styles.list}
    />
  );
}

const styles = StyleSheet.create({
  list: { flex: 1, backgroundColor: colors.canvas },
  content: { padding: 24, width: '100%', maxWidth: 560, alignSelf: 'center', gap: 12 },
  centered: {
    flex: 1,
    padding: 24,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    backgroundColor: colors.canvas,
  },
  heading: { fontSize: 20, fontWeight: '700', color: colors.text },
  body: { marginTop: 6, fontSize: 15, lineHeight: 21, color: colors.textMuted },
  gap: { marginTop: 12, alignSelf: 'stretch' },
  card: {
    padding: 14,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.divider,
    backgroundColor: colors.background,
    ...elevation,
  },
  unread: { borderWidth: 2, borderColor: colors.primary, backgroundColor: colors.surface },
  pressed: { opacity: 0.8 },
  newTag: { fontSize: 14, fontWeight: '700', color: colors.primary },
  title: { marginTop: 4, fontSize: 17, fontWeight: '700', color: colors.text },
  note: { marginTop: 6, fontSize: 15, lineHeight: 21, color: colors.text },
  meta: { marginTop: 6, fontSize: 14, color: colors.textMuted },
  error: {
    padding: 12,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: colors.error,
    backgroundColor: colors.errorBackground,
  },
  errorText: { marginTop: 8, fontSize: 15, lineHeight: 21, color: colors.error },
});
