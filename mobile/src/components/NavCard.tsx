import { Pressable, StyleSheet, Text, View } from 'react-native';

import { Icon, type IconName } from '@/components/Icon';
import { colors, elevation, radius, space, type } from '@/theme';

/**
 * A tappable row that opens a screen: icon, title, short description, chevron
 * (LS-27). Read as one button named by its title; the description is the hint.
 */
export function NavCard({
  title,
  description,
  icon,
  onPress,
  badge,
}: {
  title: string;
  description: string;
  icon: IconName;
  onPress: () => void;
  /** Short extra text, e.g. "2 new"; included in the button's name. */
  badge?: string;
}) {
  const name = badge ? `${title} (${badge})` : title;
  return (
    <Pressable
      accessibilityHint={description}
      accessibilityLabel={name}
      accessibilityRole="button"
      onPress={onPress}
      style={({ pressed }) => [styles.card, pressed && styles.pressed]}
    >
      <View style={styles.iconWrap}>
        <Icon color={colors.primary} name={icon} size={22} />
      </View>
      <View style={styles.text}>
        <View style={styles.titleRow}>
          <Text style={styles.title}>{title}</Text>
          {badge ? <Text style={styles.badge}>{badge}</Text> : null}
        </View>
        <Text style={styles.description}>{description}</Text>
      </View>
      <Icon color={colors.textMuted} name="chevron-forward" size={20} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    minHeight: 72,
    padding: space.md,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.divider,
    backgroundColor: colors.background,
    ...elevation,
  },
  pressed: { opacity: 0.85 },
  iconWrap: {
    width: 44,
    height: 44,
    borderRadius: 22,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.primarySoft,
  },
  text: { flex: 1 },
  titleRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm, flexWrap: 'wrap' },
  title: { ...type.body, fontWeight: '700', color: colors.text },
  badge: {
    paddingHorizontal: 8,
    paddingVertical: 1,
    borderRadius: 999,
    overflow: 'hidden',
    backgroundColor: colors.primary,
    color: colors.onPrimary,
    fontSize: 13,
    fontWeight: '700',
  },
  description: { ...type.small, color: colors.textMuted, marginTop: 2 },
});
