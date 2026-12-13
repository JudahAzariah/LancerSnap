import { StyleSheet, Text, View } from 'react-native';

import { Icon } from '@/components/Icon';
import { colors, radius } from '@/theme';

/**
 * Emergency boundary (RC-08, DD-09): LancerSnap is a reporting tool and does
 * not dispatch help. Shown wherever a student starts or continues a report.
 */
const HEADING = 'Not for emergencies';
const MESSAGE =
  'LancerSnap does not contact emergency services. If someone is in danger or needs help right away, call 911 or contact campus safety directly.';

export function EmergencyNotice() {
  // One accessible element (LS-35): a screen reader reads the heading and the
  // 911 message together as a single alert, so neither can be skipped alone.
  return (
    <View
      accessible
      accessibilityLabel={`${HEADING}. ${MESSAGE}`}
      accessibilityRole="alert"
      style={styles.box}
    >
      <View style={styles.headingRow}>
        <Icon color={colors.warningBorder} name="warning-outline" size={20} />
        <Text style={styles.heading}>{HEADING}</Text>
      </View>
      <Text style={styles.body}>{MESSAGE}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    padding: 14,
    borderRadius: radius.md,
    borderWidth: 2,
    borderColor: colors.warningBorder,
    backgroundColor: colors.warningBackground,
  },
  headingRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  heading: { fontSize: 16, fontWeight: '700', color: colors.text },
  body: { marginTop: 4, fontSize: 15, lineHeight: 21, color: colors.text },
});
