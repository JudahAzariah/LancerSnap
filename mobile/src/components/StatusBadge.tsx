import { StyleSheet, Text, View } from 'react-native';

import { Icon } from '@/components/Icon';
import { statusLabel } from '@/report/status';
import { colors, statusColors } from '@/theme';

/**
 * A report's status as a labelled badge. The word carries the meaning; the
 * colour and icon only repeat it (RC-11, LS-27).
 */
export function StatusBadge({ status }: { status: string }) {
  const label = statusLabel(status);
  const tone = statusColors[status] ?? {
    fg: colors.text,
    bg: colors.surface,
    icon: 'ellipse-outline',
  };
  return (
    <View
      accessibilityLabel={`Status: ${label}`}
      accessible
      style={[styles.badge, { backgroundColor: tone.bg, borderColor: tone.fg }]}
    >
      <Icon color={tone.fg} name={tone.icon} size={15} />
      <Text style={[styles.text, { color: tone.fg }]}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    alignSelf: 'flex-start',
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 999,
    borderWidth: 1,
  },
  text: { fontSize: 14, fontWeight: '700' },
});
