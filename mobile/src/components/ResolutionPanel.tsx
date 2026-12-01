import { useState } from 'react';
import { StyleSheet, Text, TextInput, View } from 'react-native';

import { Button } from '@/components/Button';
import { ApiError } from '@/lib/api';
import { formatDateTime } from '@/report/status';
import { MAX_REOPEN_REASON, type ReportDetails, reopenReport } from '@/report/tracking';
import { colors, elevation, radius } from '@/theme';

/**
 * How a report was resolved, and the student's way to say it is not fixed
 * (LS-22; US-10, US-05, RC-12). The backend decides who may reopen and when;
 * this only offers it when the report says the caller can.
 */
export function ResolutionPanel({
  report,
  isStudent,
  onReopened,
}: {
  report: ReportDetails;
  isStudent: boolean;
  onReopened: (report: ReportDetails) => void;
}) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send() {
    setSending(true);
    setError(null);
    try {
      onReopened(await reopenReport(report.id, reason.trim() || null));
    } catch (failure) {
      setSending(false);
      setError(
        failure instanceof ApiError && failure.detail
          ? failure.detail
          : 'The report could not be reopened. Check your connection and try again.',
      );
    }
  }

  const closedForStudent = isStudent && report.status === 'closed';
  // Reopening is the student's own action; the backend enforces it too.
  const canReopen = isStudent && report.can_reopen;
  if (!report.resolution && !canReopen && !closedForStudent) return null;

  return (
    <View style={styles.box}>
      {report.resolution ? (
        <View accessible>
          <Text accessibilityRole="header" style={styles.heading}>
            How it was resolved
          </Text>
          <Text style={styles.value}>{report.resolution.note ?? 'No details were given.'}</Text>
          <Text style={styles.meta}>
            Resolved on {formatDateTime(report.resolution.resolved_at)}
          </Text>
        </View>
      ) : null}

      {canReopen && !open ? (
        <View>
          <Text style={styles.question}>Is the problem still there?</Text>
          <View style={styles.gap}>
            <Button
              accessibilityHint="Tell campus staff the issue is not fixed"
              label="Reopen this report"
              onPress={() => setOpen(true)}
              variant="secondary"
            />
          </View>
        </View>
      ) : null}

      {canReopen && open ? (
        <View>
          <Text style={styles.label} nativeID="reopen-reason-label">
            What is still wrong? (optional)
          </Text>
          <Text style={styles.meta}>Campus staff will see this with the reopened report.</Text>
          <TextInput
            accessibilityLabel="What is still wrong? (optional)"
            accessibilityLabelledBy="reopen-reason-label"
            maxLength={MAX_REOPEN_REASON}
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
              disabled={sending}
              label={sending ? 'Reopening…' : 'Reopen report'}
              onPress={send}
            />
          </View>
          <View style={styles.gap}>
            <Button
              disabled={sending}
              label="Cancel"
              onPress={() => {
                setOpen(false);
                setError(null);
              }}
              variant="secondary"
            />
          </View>
        </View>
      ) : null}

      {closedForStudent ? (
        <Text style={styles.meta}>
          This report is closed and can no longer be reopened. If the problem is back, submit a new
          report.
        </Text>
      ) : null}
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
  heading: { fontSize: 16, fontWeight: '700', color: colors.text },
  question: { marginTop: 12, fontSize: 16, fontWeight: '600', color: colors.text },
  label: { marginTop: 12, fontSize: 15, fontWeight: '700', color: colors.text },
  value: { marginTop: 6, fontSize: 16, lineHeight: 22, color: colors.text },
  meta: { marginTop: 6, fontSize: 14, lineHeight: 20, color: colors.textMuted },
  gap: { marginTop: 12 },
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
  errorText: { marginTop: 8, fontSize: 15, lineHeight: 21, color: colors.error },
});
