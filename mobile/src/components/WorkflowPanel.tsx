import { useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TextInput, View } from 'react-native';

import { Button } from '@/components/Button';
import { ChoiceList } from '@/components/ChoiceList';
import { ApiError } from '@/lib/api';
import { formatDateTime, type ReportStatus, statusLabel } from '@/report/status';
import {
  deliveryLabel,
  describeChange,
  fetchTeams,
  fetchWorkflow,
  MAX_NOTE_LENGTH,
  statusActionLabel,
  type TeamOption,
  updateAssignee,
  updateStatus,
  updateTeam,
  type Workflow,
} from '@/staff/workflow';
import { colors, elevation, radius } from '@/theme';

type LoadState =
  { status: 'loading' } | { status: 'ready'; workflow: Workflow } | { status: 'error' };
type Mode = 'idle' | 'assign' | 'team';

function failureText(failure: unknown, fallback: string): string {
  return failure instanceof ApiError && failure.detail ? failure.detail : fallback;
}

/**
 * Who handles a report and its status, for staff handling it (LS-20; US-09,
 * RC-03, RC-12, RISK-02). Only the changes the backend says are allowed are
 * offered, and the backend checks them again.
 */
export function WorkflowPanel({
  reportId,
  myUserId,
  refreshKey,
  onChanged,
  onSentToAnotherTeam,
}: {
  reportId: string;
  myUserId: string;
  refreshKey: number;
  /** The status changed, so the report details should reload. */
  onChanged: () => void;
  /** The report went to another team; the caller may no longer see it. */
  onSentToAnotherTeam: (teamName: string) => void;
}) {
  const [state, setState] = useState<LoadState>({ status: 'loading' });
  const [mode, setMode] = useState<Mode>('idle');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusNote, setStatusNote] = useState('');

  // Bumped to load the stored state again.
  const [attempt, setAttempt] = useState(0);
  const load = () => setAttempt((count) => count + 1);

  useEffect(() => {
    let active = true;
    fetchWorkflow(reportId)
      .then((workflow) => {
        if (active) setState({ status: 'ready', workflow });
      })
      .catch(() => {
        if (active) setState({ status: 'error' });
      });
    return () => {
      active = false;
    };
  }, [reportId, refreshKey, attempt]);

  async function run(action: () => Promise<Workflow>, fallback: string, statusChanged = false) {
    setBusy(true);
    setError(null);
    try {
      const workflow = await action();
      setState({ status: 'ready', workflow });
      setMode('idle');
      if (statusChanged) {
        setStatusNote('');
        onChanged();
      }
    } catch (failure) {
      setError(failureText(failure, fallback));
      // Show what is really stored now, in case someone else changed it.
      load();
    } finally {
      setBusy(false);
    }
  }

  if (state.status === 'loading') {
    return (
      <View style={[styles.box, styles.row]}>
        <ActivityIndicator color={colors.primary} />
        <Text style={styles.body}>Loading who handles this report…</Text>
      </View>
    );
  }
  if (state.status === 'error') {
    return (
      <View style={styles.box}>
        <Text accessibilityRole="alert" style={styles.errorText}>
          Who handles this report could not be loaded.
        </Text>
        <View style={styles.gap}>
          <Button
            label="Try again"
            onPress={() => {
              setState({ status: 'loading' });
              load();
            }}
            variant="secondary"
          />
        </View>
      </View>
    );
  }

  const { workflow } = state;
  const isMine = workflow.assignee?.id === myUserId;
  const canAccept =
    workflow.can_change_assignment &&
    !isMine &&
    workflow.team_members.some((member) => member.id === myUserId);
  const note = statusNote.trim() || null;
  // Resolving needs a note telling the student how (LS-22; US-10).
  const resolving = workflow.next_statuses.includes('resolved');
  const noteLabel = resolving
    ? 'Resolution note for the student (needed to resolve)'
    : 'Note for the student (optional)';

  return (
    <View style={styles.box}>
      <Text accessibilityRole="header" style={styles.heading}>
        Handling (staff only)
      </Text>
      <Text style={styles.label}>Team</Text>
      <Text style={styles.value}>{workflow.team?.name ?? 'No team'}</Text>
      <Text style={styles.label}>Handled by</Text>
      <Text style={styles.value}>
        {workflow.assignee ? `${workflow.assignee.name}${isMine ? ' (you)' : ''}` : 'Nobody yet'}
      </Text>

      {workflow.in_manual_review ? (
        <Text style={styles.notice}>
          This report is waiting in manual review. Send it to a team from Manual review first.
        </Text>
      ) : null}

      {error ? (
        <Text accessibilityRole="alert" style={styles.errorText}>
          {error}
        </Text>
      ) : null}

      {workflow.can_change_assignment && mode === 'idle' ? (
        <View>
          {canAccept ? (
            <View style={styles.gap}>
              <Button
                busy={busy}
                disabled={busy}
                label="Accept (assign to me)"
                onPress={() =>
                  run(() => updateAssignee(reportId, myUserId), 'The report could not be accepted.')
                }
              />
            </View>
          ) : null}
          <View style={styles.gap}>
            <Button
              disabled={busy || workflow.team_members.length === 0}
              label="Assign to a team member"
              onPress={() => setMode('assign')}
              variant="secondary"
            />
          </View>
          {workflow.team_members.length === 0 ? (
            <Text style={styles.meta}>No staff members are on this team yet.</Text>
          ) : null}
          {workflow.assignee ? (
            <View style={styles.gap}>
              <Button
                disabled={busy}
                label="Unassign (nobody handles it)"
                onPress={() =>
                  run(() => updateAssignee(reportId, null), 'The report could not be unassigned.')
                }
                variant="secondary"
              />
            </View>
          ) : null}
        </View>
      ) : null}

      {mode === 'assign' ? (
        <AssignPicker
          busy={busy}
          current={workflow.assignee?.id ?? null}
          members={workflow.team_members}
          onCancel={() => setMode('idle')}
          onSave={(userId) =>
            run(() => updateAssignee(reportId, userId), 'The report could not be assigned.')
          }
        />
      ) : null}

      {workflow.next_statuses.length > 0 && mode === 'idle' ? (
        <View>
          <Text style={styles.label} nativeID="status-note-label">
            {noteLabel}
          </Text>
          <Text style={styles.meta}>
            {resolving
              ? 'Say what was done. The student sees this with the Resolved status.'
              : 'The student will see this note in their status history.'}
          </Text>
          <TextInput
            accessibilityLabel={noteLabel}
            accessibilityLabelledBy="status-note-label"
            maxLength={MAX_NOTE_LENGTH}
            multiline
            onChangeText={setStatusNote}
            style={styles.input}
            textAlignVertical="top"
            value={statusNote}
          />
          {workflow.next_statuses.map((next: ReportStatus) => (
            <View key={next} style={styles.gap}>
              <Button
                busy={busy}
                disabled={busy || (next === 'resolved' && !note)}
                label={statusActionLabel(next)}
                onPress={() =>
                  run(
                    () => updateStatus(reportId, next, note),
                    'The status could not be changed.',
                    true,
                  )
                }
              />
            </View>
          ))}
        </View>
      ) : null}

      {workflow.status === 'closed' ? (
        <Text style={styles.notice}>This report is closed. Its status can no longer change.</Text>
      ) : null}
      {workflow.status === 'resolved' ? (
        <Text style={styles.meta}>
          Resolved. Close it when the work is finished. The student can reopen it only while it is
          Resolved.
        </Text>
      ) : null}

      {workflow.can_change_assignment && mode === 'idle' ? (
        <View style={styles.gap}>
          <Button
            disabled={busy}
            label="Send to another team"
            onPress={() => setMode('team')}
            variant="secondary"
          />
        </View>
      ) : null}

      {mode === 'team' ? (
        <TeamPicker
          currentTeamId={workflow.team?.id ?? null}
          onCancel={() => setMode('idle')}
          onSent={onSentToAnotherTeam}
          reportId={reportId}
        />
      ) : null}

      <Text accessibilityRole="header" style={styles.subheading}>
        Assignment history (staff only)
      </Text>
      {workflow.history.length === 0 ? (
        <Text style={styles.meta}>No changes yet.</Text>
      ) : (
        [...workflow.history].reverse().map((change, index) => (
          <View key={`${change.created_at}-${index}`} accessible style={styles.historyItem}>
            <Text style={styles.historyText}>{describeChange(change)}</Text>
            <Text style={styles.meta}>{formatDateTime(change.created_at)}</Text>
            {change.note ? <Text style={styles.value}>Reason: {change.note}</Text> : null}
          </View>
        ))
      )}
      <Text accessibilityRole="header" style={styles.subheading}>
        Updates sent to the student
      </Text>
      {workflow.student_updates.length === 0 ? (
        <Text style={styles.meta}>None yet.</Text>
      ) : (
        [...workflow.student_updates].reverse().map((update, index) => (
          <View key={`${update.created_at}-${index}`} accessible style={styles.historyItem}>
            <Text style={styles.historyText}>Now {statusLabel(update.to_status)}</Text>
            <Text style={styles.value}>{deliveryLabel(update)}</Text>
            <Text style={styles.meta}>{formatDateTime(update.created_at)}</Text>
          </View>
        ))
      )}
      <Text style={styles.meta}>
        If an update was not delivered, the student still sees the status in their report.
      </Text>
      <Text style={styles.meta}>Current status: {statusLabel(workflow.status)}</Text>
    </View>
  );
}

function AssignPicker({
  members,
  current,
  busy,
  onSave,
  onCancel,
}: {
  members: Workflow['team_members'];
  current: string | null;
  busy: boolean;
  onSave: (userId: string) => void;
  onCancel: () => void;
}) {
  const [selected, setSelected] = useState<string | null>(current);
  return (
    <View>
      <ChoiceList
        label="Assign to"
        onSelect={setSelected}
        options={members.map((member) => ({
          value: member.id,
          label: member.name,
        }))}
        selected={selected}
      />
      <View style={styles.gap}>
        <Button
          busy={busy}
          disabled={busy || !selected || selected === current}
          label="Save assignment"
          onPress={() => selected && onSave(selected)}
        />
      </View>
      <View style={styles.gap}>
        <Button disabled={busy} label="Cancel" onPress={onCancel} variant="secondary" />
      </View>
    </View>
  );
}

type TeamsState =
  { status: 'loading' } | { status: 'ready'; teams: TeamOption[] } | { status: 'error' };

function TeamPicker({
  reportId,
  currentTeamId,
  onSent,
  onCancel,
}: {
  reportId: string;
  currentTeamId: string | null;
  onSent: (teamName: string) => void;
  onCancel: () => void;
}) {
  const [teams, setTeams] = useState<TeamsState>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [reason, setReason] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchTeams()
      .then((list) => {
        if (active)
          setTeams({
            status: 'ready',
            teams: list.filter((t) => t.id !== currentTeamId),
          });
      })
      .catch(() => {
        if (active) setTeams({ status: 'error' });
      });
    return () => {
      active = false;
    };
  }, [attempt, currentTeamId]);

  async function send() {
    if (teams.status !== 'ready' || !selected) return;
    const team = teams.teams.find((t) => t.id === selected);
    setSending(true);
    setError(null);
    try {
      await updateTeam(reportId, selected, reason.trim() || null);
      onSent(team?.name ?? 'the new team');
    } catch (failure) {
      setSending(false);
      setError(
        failureText(failure, 'The report could not be sent. Check your connection and try again.'),
      );
    }
  }

  return (
    <View>
      <Text style={styles.label}>Send to another team</Text>
      <Text style={styles.meta}>
        Use this when the report is with the wrong team. It goes back to Assigned for the new team,
        and you may no longer see it.
      </Text>
      {teams.status === 'loading' ? (
        <View style={styles.row}>
          <ActivityIndicator color={colors.primary} />
          <Text style={styles.body}>Loading teams…</Text>
        </View>
      ) : null}
      {teams.status === 'error' ? (
        <View>
          <Text accessibilityRole="alert" style={styles.errorText}>
            The teams could not be loaded.
          </Text>
          <View style={styles.gap}>
            <Button
              label="Try again"
              onPress={() => {
                setTeams({ status: 'loading' });
                setAttempt((count) => count + 1);
              }}
              variant="secondary"
            />
          </View>
        </View>
      ) : null}
      {teams.status === 'ready' ? (
        <ChoiceList
          label="Team"
          onSelect={setSelected}
          options={teams.teams.map((team) => ({
            value: team.id,
            label: team.name,
          }))}
          selected={selected}
        />
      ) : null}
      <Text style={styles.label} nativeID="team-reason-label">
        Reason (optional, staff only)
      </Text>
      <TextInput
        accessibilityLabel="Reason (optional, staff only)"
        accessibilityLabelledBy="team-reason-label"
        maxLength={MAX_NOTE_LENGTH}
        multiline
        onChangeText={setReason}
        style={styles.input}
        textAlignVertical="top"
        value={reason}
      />
      {error ? (
        <Text accessibilityRole="alert" style={styles.errorText}>
          {error}
        </Text>
      ) : null}
      <View style={styles.gap}>
        <Button
          busy={sending}
          disabled={sending || !selected}
          label={sending ? 'Sending…' : 'Send to this team'}
          onPress={send}
        />
      </View>
      <View style={styles.gap}>
        <Button disabled={sending} label="Cancel" onPress={onCancel} variant="secondary" />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    marginTop: 16,
    padding: 14,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.divider,
    backgroundColor: colors.background,
    ...elevation,
  },
  row: { marginTop: 8, flexDirection: 'row', alignItems: 'center', gap: 8 },
  gap: { marginTop: 12 },
  heading: { fontSize: 17, fontWeight: '700', color: colors.text },
  subheading: {
    marginTop: 20,
    fontSize: 16,
    fontWeight: '700',
    color: colors.text,
  },
  label: { marginTop: 14, fontSize: 15, fontWeight: '700', color: colors.text },
  value: {
    marginTop: 4,
    fontSize: 16,
    lineHeight: 22,
    color: colors.textMuted,
  },
  body: { fontSize: 15, lineHeight: 21, color: colors.textMuted },
  meta: { marginTop: 4, fontSize: 14, lineHeight: 20, color: colors.textMuted },
  notice: {
    marginTop: 12,
    fontSize: 15,
    lineHeight: 21,
    color: colors.text,
    fontWeight: '600',
  },
  input: {
    marginTop: 6,
    minHeight: 70,
    padding: 10,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.background,
    fontSize: 15,
    color: colors.text,
  },
  historyItem: {
    marginTop: 10,
    paddingLeft: 12,
    borderLeftWidth: 3,
    borderLeftColor: colors.border,
  },
  historyText: { fontSize: 15, fontWeight: '600', color: colors.text },
  errorText: {
    marginTop: 8,
    fontSize: 15,
    lineHeight: 21,
    color: colors.error,
  },
});
