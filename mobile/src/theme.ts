/**
 * LancerSnap design tokens (LS-27 visual refresh).
 *
 * Every text/background pair used by the app meets WCAG AA (4.5:1), and
 * borders and indicators that carry meaning meet 3:1 (RC-11). The pairs are
 * checked in `__tests__/accessibility-audit.test.tsx`; add any new pair there.
 * Colour only ever repeats what words or icons already say.
 */
import { Platform, type ViewStyle } from 'react-native';

export const colors = {
  /** Screen background behind cards. */
  canvas: '#F5F7FB',
  /** Cards, inputs, and buttons. */
  background: '#FFFFFF',
  /** Quiet panels inside cards. */
  surface: '#F1F4F9',
  text: '#0F172A',
  textMuted: '#3F4B5E',
  primary: '#1D4ED8',
  primaryDark: '#1E3A8A',
  primarySoft: '#EAF0FF',
  onPrimary: '#FFFFFF',
  /** Secondary text on the dark header. */
  onPrimaryMuted: '#DBE5FF',
  /** Borders of inputs and controls (3:1 against white). */
  border: '#64748B',
  /** Decorative card outlines; never the only boundary of a control. */
  divider: '#E2E8F0',
  error: '#B91C1C',
  errorBackground: '#FEF2F2',
  success: '#047857',
  successBackground: '#ECFDF5',
  disabled: '#64748B',
  warningBorder: '#92400E',
  warningBackground: '#FFFBEB',
} as const;

/** Report status colours, always shown with the status word and an icon. */
export const statusColors: Record<string, { fg: string; bg: string; icon: IconName }> = {
  submitted: { fg: '#334155', bg: '#F1F5F9', icon: 'paper-plane-outline' },
  assigned: { fg: '#1D4ED8', bg: '#EAF0FF', icon: 'people-outline' },
  in_progress: { fg: '#92400E', bg: '#FFFBEB', icon: 'construct-outline' },
  resolved: { fg: '#047857', bg: '#ECFDF5', icon: 'checkmark-circle-outline' },
  reopened: { fg: '#6D28D9', bg: '#F5F3FF', icon: 'refresh-outline' },
  closed: { fg: '#374151', bg: '#F3F4F6', icon: 'lock-closed-outline' },
};

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 } as const;
export const radius = { sm: 8, md: 12, lg: 16, pill: 999 } as const;

export const type = {
  display: { fontSize: 28, fontWeight: '800' as const, letterSpacing: -0.3 },
  title: { fontSize: 22, fontWeight: '700' as const },
  heading: { fontSize: 18, fontWeight: '700' as const },
  body: { fontSize: 16, lineHeight: 23 },
  small: { fontSize: 14, lineHeight: 20 },
  caption: { fontSize: 13, lineHeight: 18 },
};

/** A soft card shadow that works on iOS, Android, and the web. */
export const elevation: ViewStyle = Platform.select({
  web: { boxShadow: '0 1px 2px rgba(15, 23, 42, 0.06), 0 4px 12px rgba(15, 23, 42, 0.06)' },
  default: {
    shadowColor: '#0F172A',
    shadowOpacity: 0.08,
    shadowRadius: 10,
    shadowOffset: { width: 0, height: 3 },
    elevation: 2,
  },
}) as ViewStyle;

/** Icon names from Ionicons (@expo/vector-icons). */
export type IconName = import('@/components/Icon').IconName;
