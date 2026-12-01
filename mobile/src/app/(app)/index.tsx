import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { useAuth } from '@/auth/AuthProvider';
import { type Role, teamsLine, useProfile } from '@/auth/ProfileProvider';
import { Button } from '@/components/Button';
import { EmergencyNotice } from '@/components/EmergencyNotice';
import { Icon } from '@/components/Icon';
import { NavCard } from '@/components/NavCard';
import { fetchUnreadCount } from '@/notifications/api';
import { colors, radius, space, type } from '@/theme';

const ROLE_LABEL: Record<Role, string> = {
  student: 'Student',
  staff: 'Campus staff',
  administrator: 'Administrator',
};

export default function HomeScreen() {
  const { session, signOut } = useAuth();
  const profile = useProfile();
  const [signingOut, setSigningOut] = useState(false);
  const [signOutError, setSignOutError] = useState<string | null>(null);
  // Unread in-app notifications (LS-21); null until known or if it cannot be loaded.
  const [unread, setUnread] = useState<number | null>(null);
  const isStudent = profile.status === 'ready' && profile.profile.role === 'student';

  useFocusEffect(
    useCallback(() => {
      if (!isStudent) return;
      let active = true;
      fetchUnreadCount()
        .then((count) => {
          if (active) setUnread(count);
        })
        .catch(() => {
          if (active) setUnread(null);
        });
      return () => {
        active = false;
      };
    }, [isStudent]),
  );

  async function handleSignOut() {
    setSignOutError(null);
    setSigningOut(true);
    const message = await signOut();
    if (message) {
      setSignOutError(message);
      setSigningOut(false);
    }
  }

  return (
    <SafeAreaView edges={['top']} style={styles.safeArea}>
      <ScrollView contentContainerStyle={styles.scrollContent} style={styles.scroll}>
        {/* Header band: app name, who is signed in, and their role. */}
        <View style={styles.hero}>
          <View style={styles.heroInner}>
            <View style={styles.brandRow}>
              <View style={styles.logo}>
                <Icon color={colors.primaryDark} name="camera" size={22} />
              </View>
              <View>
                <Text accessibilityRole="header" style={styles.title}>
                  LancerSnap
                </Text>
                <Text style={styles.tagline}>Campus issue reporting</Text>
              </View>
            </View>
            <Text style={styles.heroText}>
              Signed in as {session?.user.email ?? 'your account'}.
            </Text>
            {profile.status === 'ready' ? (
              <View style={styles.rolePill}>
                <Icon color={colors.primaryDark} name="person-circle-outline" size={16} />
                <Text style={styles.rolePillText}>Role: {ROLE_LABEL[profile.profile.role]}</Text>
              </View>
            ) : null}
          </View>
        </View>

        <View style={styles.content}>
          {profile.status === 'loading' ? (
            <View style={styles.statusRow}>
              <ActivityIndicator color={colors.primary} />
              <Text style={styles.body}>Loading your account…</Text>
            </View>
          ) : null}

          {profile.status === 'error' ? (
            <View accessibilityRole="alert" style={styles.errorBox}>
              <Text style={styles.errorText}>
                Could not load your account from the server. Check your connection and try again.
              </Text>
              <View style={styles.gap}>
                <Button label="Try again" onPress={profile.retry} variant="secondary" />
              </View>
            </View>
          ) : null}

          {profile.status === 'ready' && profile.profile.role === 'student' ? (
            <View>
              <Button
                large
                icon="camera"
                label="Snap & Report"
                accessibilityHint="Report a campus issue by taking or choosing a photo"
                onPress={() => router.push('/report/new')}
              />
              <Text style={styles.helper}>
                Take a photo of a campus issue and tell us where it is. You do not need to know who
                handles it.
              </Text>
              <View style={styles.cards}>
                <NavCard
                  description="See the reports you have submitted and their status"
                  icon="document-text-outline"
                  onPress={() => router.push('/my-reports')}
                  title="My reports"
                />
                <NavCard
                  badge={unread ? `${unread} new` : undefined}
                  description="Updates from campus staff about your reports"
                  icon="notifications-outline"
                  onPress={() => router.push('/notifications')}
                  title="Notifications"
                />
              </View>
              <View style={styles.gapLarge}>
                <EmergencyNotice />
              </View>
            </View>
          ) : null}

          {profile.status === 'ready' && profile.profile.role !== 'student' ? (
            <View>
              {/* Staff see only their teams' reports, so say which teams (LS-26). */}
              {profile.profile.role === 'staff' ? (
                <View style={styles.teamsBox}>
                  <Icon color={colors.primary} name="people-outline" size={18} />
                  <Text style={styles.teamsText}>{teamsLine(profile.profile)}</Text>
                </View>
              ) : null}
              <Button
                large
                icon="file-tray-full-outline"
                label="Staff queue"
                accessibilityHint="Reports in your team queues"
                onPress={() => router.push('/staff')}
              />
              <View style={styles.cards}>
                <NavCard
                  description="Reports the AI could not route, waiting for a person"
                  icon="eye-outline"
                  onPress={() => router.push('/review')}
                  title="Manual review"
                />
                {profile.profile.role === 'administrator' ? (
                  <>
                    <Text accessibilityRole="header" style={styles.groupLabel}>
                      Administration
                    </Text>
                    <NavCard
                      description="Choose which team receives each category of report"
                      icon="git-branch-outline"
                      onPress={() => router.push('/admin/routing')}
                      title="Routing settings"
                    />
                    <NavCard
                      description="Set roles and put campus staff on teams"
                      icon="people-outline"
                      onPress={() => router.push('/admin/users')}
                      title="Users & teams"
                    />
                    <NavCard
                      description="Counts of reports by status, category, location, and time"
                      icon="bar-chart-outline"
                      onPress={() => router.push('/admin/analytics')}
                      title="Report trends"
                    />
                  </>
                ) : null}
              </View>
            </View>
          ) : null}

          {signOutError ? (
            <Text accessibilityRole="alert" style={styles.errorText}>
              Could not sign out: {signOutError}
            </Text>
          ) : null}

          <View style={styles.signOut}>
            <Button
              busy={signingOut}
              icon="log-out-outline"
              label={signingOut ? 'Signing out…' : 'Sign out'}
              onPress={handleSignOut}
              variant="secondary"
            />
          </View>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safeArea: { flex: 1, backgroundColor: colors.primaryDark },
  scroll: { flex: 1, backgroundColor: colors.canvas },
  scrollContent: { flexGrow: 1, paddingBottom: space.xxl },
  hero: {
    backgroundColor: colors.primaryDark,
    paddingHorizontal: space.xl,
    paddingTop: space.xl,
    paddingBottom: space.xl + space.sm,
    borderBottomLeftRadius: radius.lg + 8,
    borderBottomRightRadius: radius.lg + 8,
  },
  heroInner: { width: '100%', maxWidth: 520, alignSelf: 'center' },
  brandRow: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  logo: {
    width: 44,
    height: 44,
    borderRadius: radius.md,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.background,
  },
  title: { ...type.display, color: colors.onPrimary },
  tagline: { ...type.small, color: colors.onPrimaryMuted },
  heroText: { ...type.body, marginTop: space.lg, color: colors.onPrimary },
  rolePill: {
    marginTop: space.sm,
    alignSelf: 'flex-start',
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: radius.pill,
    backgroundColor: colors.background,
  },
  rolePillText: { fontSize: 14, fontWeight: '700', color: colors.primaryDark },
  content: {
    width: '100%',
    maxWidth: 520,
    alignSelf: 'center',
    paddingHorizontal: space.xl,
    paddingTop: space.xl,
  },
  body: { ...type.body, color: colors.textMuted },
  statusRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  helper: { ...type.small, marginTop: space.md, color: colors.textMuted },
  cards: { marginTop: space.xl, gap: space.md },
  groupLabel: {
    marginTop: space.md,
    fontSize: 13,
    fontWeight: '700',
    letterSpacing: 0.6,
    textTransform: 'uppercase',
    color: colors.textMuted,
  },
  teamsBox: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    marginBottom: space.lg,
    padding: space.md,
    borderRadius: radius.md,
    backgroundColor: colors.primarySoft,
  },
  teamsText: { ...type.small, flex: 1, color: colors.text, fontWeight: '600' },
  gap: { marginTop: space.lg },
  gapLarge: { marginTop: space.xl },
  errorBox: {
    padding: space.md,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.error,
    backgroundColor: colors.errorBackground,
  },
  errorText: { marginTop: 4, fontSize: 15, color: colors.error },
  signOut: { marginTop: space.xxl },
});
