import type { ReactNode } from 'react';
import { StyleSheet, Text, View, type StyleProp, type ViewStyle } from 'react-native';

import { Icon, type IconName } from '@/components/Icon';
import { colors, elevation, radius, space, type } from '@/theme';

/** A white card on the screen background (LS-27). */
export function Card({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  return <View style={[styles.card, style]}>{children}</View>;
}

/** A section heading with an optional icon; announced as a heading. */
export function SectionHeading({
  title,
  icon,
  style,
}: {
  title: string;
  icon?: IconName;
  style?: StyleProp<ViewStyle>;
}) {
  return (
    <View style={[styles.heading, style]}>
      {icon ? <Icon color={colors.primary} name={icon} size={20} /> : null}
      <Text accessibilityRole="header" style={styles.headingText}>
        {title}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.background,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.divider,
    padding: space.lg,
    ...elevation,
  },
  heading: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  headingText: { ...type.heading, color: colors.text },
});
