import { useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';

import type { Team } from '@/admin/routing';
import {
  type AdminUser,
  addToTeam,
  fetchUsersAndTeams,
  matchesSearch,
  removeFromTeam,
  ROLE_LABELS,
  setRole,
} from '@/admin/users';
import { type Role, useProfile } from '@/auth/ProfileProvider';
import { Button } from '@/components/Button';
import { ChoiceList } from '@/components/ChoiceList';
import { ApiError } from '@/lib/api';
import { colors, elevation, radius } from '@/theme';

type LoadState =
  | { status: 'loading' }
  | { status: 'ready'; users: AdminUser[]; teams: Team[] }
  | { status: 'error' };

const ROLES: Role[] = ['student', 'staff', 'administrator'];

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError && error.detail ? error.detail : fallback;
}

/**
 * Users & teams for administrators (LS-26; SDD §2.2, RC-01, RC-05): each
 * person's LancerSnap role and, for staff, which teams' reports they handle.
 */
export default function UsersScreen() {
  const profile = useProfile();
  const myId = profile.status === 'ready' ? profile.profile.id : null;
  const [state, setState] = useState<LoadState>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const [query, setQuery] = useState('');

  useEffect(() => {
    let active = true;
    fetchUsersAndTeams()
      .then(({ users, teams }) => {
        if (active) setState({ status: 'ready', users, teams });
      })
      .catch(() => {
        if (active) setState({ status: 'error' });
      });
    return () => {
      active = false;
    };
  }, [attempt]);

  function replaceUser(updated: AdminUser) {
    setState((current) =>
      current.status === 'ready'
        ? { ...current, users: current.users.map((u) => (u.id === updated.id ? updated : u)) }
        : current,
    );
  }

  if (state.status === 'loading') {
    return (
      <View style={styles.centered}>
        <ActivityIndicator color={colors.primary} />
        <Text style={styles.body}>Loading users…</Text>
      </View>
    );
  }
  if (state.status === 'error') {
    return (
      <View style={styles.centered}>
        <Text accessibilityRole="alert" style={styles.errorText}>
          Users could not be loaded. Check your connection and try again.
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
    );
  }

  const shown = state.users.filter((user) => matchesSearch(user, query));
  return (
    <ScrollView contentContainerStyle={styles.content} style={styles.scroll}>
      <Text accessibilityRole="header" style={styles.title}>
        Users & teams
      </Text>
      <Text style={styles.body}>
        {"Accounts are created in Supabase. Here you set each person's LancerSnap role and, for " +
          "campus staff, which teams' reports they handle. Staff on a team can accept and be " +
          "assigned that team's reports."}
      </Text>

      <Text nativeID="user-search-label" style={styles.label}>
        Find by email
      </Text>
      <TextInput
        accessibilityLabel="Find by email"
        accessibilityLabelledBy="user-search-label"
        autoCapitalize="none"
        autoCorrect={false}
        onChangeText={setQuery}
        style={styles.input}
        value={query}
      />
      <Text accessibilityLiveRegion="polite" style={styles.meta}>
        {shown.length === 1 ? '1 user' : `${shown.length} users`}
      </Text>

      {shown.map((user) => (
        <UserCard
          key={user.id}
          isMe={user.id === myId}
          onChanged={replaceUser}
          teams={state.teams}
          user={user}
        />
      ))}
    </ScrollView>
  );
}

function UserCard({
  user,
  teams,
  isMe,
  onChanged,
}: {
  user: AdminUser;
  teams: Team[];
  isMe: boolean;
  onChanged: (user: AdminUser) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [role, setRoleChoice] = useState<Role>(user.role);
  const [teamChoice, setTeamChoice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const teamName = (id: string) => teams.find((t) => t.id === id)?.name ?? 'Unknown team';
  const myTeams = user.team_ids.map((id) => ({ id, name: teamName(id) }));
  const addable = teams.filter((t) => t.is_active && !user.team_ids.includes(t.id));
  const name = user.email ?? 'No email';

  async function run(action: () => Promise<AdminUser>, message: string, fallback: string) {
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      const updated = await action();
      onChanged(updated);
      setRoleChoice(updated.role);
      setTeamChoice(null);
      setDone(message);
    } catch (failure) {
      setError(errorText(failure, fallback));
    } finally {
      setBusy(false);
    }
  }

  return (
    <View style={styles.card}>
      <Text style={styles.cardTitle}>
        {name}
        {isMe ? ' (you)' : ''}
      </Text>
      <Text style={styles.value}>Role: {ROLE_LABELS[user.role]}</Text>
      <Text style={styles.value}>
        Teams: {myTeams.length ? myTeams.map((t) => t.name).join(', ') : 'none'}
      </Text>
      {user.role === 'staff' && myTeams.length === 0 ? (
        <Text style={styles.warning}>⚠ Not on any team yet, so this person sees no reports.</Text>
      ) : null}

      {done ? (
        <Text accessibilityLiveRegion="polite" style={styles.done}>
          ✓ {done}
        </Text>
      ) : null}
      {error ? (
        <Text accessibilityRole="alert" style={styles.errorText}>
          {error}
        </Text>
      ) : null}

      {!editing ? (
        <View style={styles.gap}>
          <Button
            accessibilityHint={`Change the role or teams of ${name}`}
            label={`Edit ${name}`}
            onPress={() => setEditing(true)}
            variant="secondary"
          />
        </View>
      ) : (
        <View>
          {isMe ? (
            <Text style={styles.meta}>
              {"You can't change your own role; another administrator must do it."}
            </Text>
          ) : (
            <View>
              <ChoiceList
                label="Role"
                onSelect={(value) => setRoleChoice(value as Role)}
                options={ROLES.map((value) => ({ value, label: ROLE_LABELS[value] }))}
                selected={role}
              />
              {user.role === 'staff' && role !== 'staff' && myTeams.length > 0 ? (
                <Text style={styles.warning}>⚠ This also removes them from all their teams.</Text>
              ) : null}
              <View style={styles.gap}>
                <Button
                  busy={busy}
                  disabled={busy || role === user.role}
                  label="Save role"
                  onPress={() =>
                    run(
                      () => setRole(user.id, role),
                      `Role set to ${ROLE_LABELS[role]}.`,
                      'The role could not be changed.',
                    )
                  }
                />
              </View>
            </View>
          )}

          <Text style={styles.label}>Teams</Text>
          {user.role !== 'staff' ? (
            <Text style={styles.meta}>
              Only campus staff can be on teams. Make this person staff first.
            </Text>
          ) : (
            <View>
              {myTeams.map((team) => (
                <View key={team.id} style={styles.gap}>
                  <Button
                    disabled={busy}
                    label={`Remove from ${team.name}`}
                    onPress={() =>
                      run(
                        async () => {
                          await removeFromTeam(user.id, team.id);
                          return {
                            ...user,
                            team_ids: user.team_ids.filter((id) => id !== team.id),
                          };
                        },
                        `Removed from ${team.name}.`,
                        'They could not be removed from the team.',
                      )
                    }
                    variant="secondary"
                  />
                </View>
              ))}
              {addable.length > 0 ? (
                <View>
                  <ChoiceList
                    label="Add to team"
                    onSelect={setTeamChoice}
                    options={addable.map((t) => ({ value: t.id, label: t.name }))}
                    selected={teamChoice}
                  />
                  <View style={styles.gap}>
                    <Button
                      busy={busy}
                      disabled={busy || !teamChoice}
                      label="Add to this team"
                      onPress={() =>
                        teamChoice &&
                        run(
                          () => addToTeam(user.id, teamChoice),
                          `Added to ${teamName(teamChoice)}.`,
                          'They could not be added to the team.',
                        )
                      }
                    />
                  </View>
                </View>
              ) : (
                <Text style={styles.meta}>They are on every active team.</Text>
              )}
            </View>
          )}
          <View style={styles.gap}>
            <Button
              disabled={busy}
              label="Done"
              onPress={() => {
                setEditing(false);
                setRoleChoice(user.role);
                setTeamChoice(null);
                setError(null);
              }}
              variant="secondary"
            />
          </View>
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  scroll: { flex: 1, backgroundColor: colors.canvas },
  content: { padding: 24, width: '100%', maxWidth: 640, alignSelf: 'center' },
  centered: {
    flex: 1,
    padding: 24,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.canvas,
  },
  title: { fontSize: 24, fontWeight: '700', color: colors.text },
  body: { marginTop: 6, fontSize: 15, lineHeight: 21, color: colors.textMuted },
  label: { marginTop: 16, fontSize: 15, fontWeight: '700', color: colors.text },
  meta: { marginTop: 6, fontSize: 14, lineHeight: 20, color: colors.textMuted },
  value: { marginTop: 4, fontSize: 15, lineHeight: 21, color: colors.textMuted },
  warning: { marginTop: 6, fontSize: 14, lineHeight: 20, color: colors.text, fontWeight: '600' },
  done: { marginTop: 8, fontSize: 14, color: colors.text, fontWeight: '600' },
  gap: { marginTop: 12 },
  input: {
    marginTop: 6,
    minHeight: 44,
    paddingHorizontal: 10,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.background,
    fontSize: 15,
    color: colors.text,
  },
  card: {
    marginTop: 14,
    padding: 14,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.divider,
    backgroundColor: colors.background,
    ...elevation,
  },
  cardTitle: { fontSize: 16, fontWeight: '700', color: colors.text },
  errorText: { marginTop: 8, fontSize: 15, lineHeight: 21, color: colors.error },
});
