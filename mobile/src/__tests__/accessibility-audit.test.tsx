/// <reference types="node" />
/**
 * Accessibility audit checks (LS-24; RC-11, RC-08, SDD §6.5).
 *
 * Automated half of the audit; the manual half (screen reader and the
 * browser accessibility tree) is recorded in docs/Security-Privacy-Accessibility-Audit.md.
 */
import { render, screen } from '@testing-library/react-native';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

import { ChoiceList } from '@/components/ChoiceList';
import { EmergencyNotice } from '@/components/EmergencyNotice';
import { StatusBadge } from '@/components/StatusBadge';
import { colors, statusColors } from '@/theme';

const SRC = join(__dirname, '..');

function sourceFiles(dir: string = SRC): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (name === '__tests__' || name === 'node_modules') return [];
    if (statSync(path).isDirectory()) return sourceFiles(path);
    return path.endsWith('.tsx') ? [path] : [];
  });
}

/** WCAG 2.x relative luminance and contrast ratio. */
function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (light + 0.05) / (dark + 0.05);
}

/** The opening tag starting at `index`, up to its closing ">" outside braces. */
function openingTag(source: string, index: number): string {
  let depth = 0;
  for (let i = index; i < source.length; i += 1) {
    const ch = source[i];
    if (ch === '{') depth += 1;
    else if (ch === '}') depth -= 1;
    else if (ch === '>' && depth === 0) return source.slice(index, i + 1);
  }
  return source.slice(index);
}

describe('Colour contrast (WCAG AA)', () => {
  // Text pairs used by the app's screens: at least 4.5:1.
  const textPairs: [string, string, string][] = [
    ['text on background', colors.text, colors.background],
    ['muted text on background', colors.textMuted, colors.background],
    ['muted text on surface', colors.textMuted, colors.surface],
    ['text on surface', colors.text, colors.surface],
    ['button label on primary', colors.onPrimary, colors.primary],
    ['primary (links, secondary buttons) on background', colors.primary, colors.background],
    ['primary on surface', colors.primary, colors.surface],
    ['error on error background', colors.error, colors.errorBackground],
    ['error on background', colors.error, colors.background],
    ['text on warning background', colors.text, colors.warningBackground],
    ['button label on disabled', colors.onPrimary, colors.disabled],
    // LS-27 visual refresh.
    ['text on the page canvas', colors.text, colors.canvas],
    ['muted text on the page canvas', colors.textMuted, colors.canvas],
    ['header title on the dark header', colors.onPrimary, colors.primaryDark],
    ['header muted text on the dark header', colors.onPrimaryMuted, colors.primaryDark],
    ['role badge text on white', colors.primaryDark, colors.background],
    ['text on the soft blue panels', colors.text, colors.primarySoft],
    ['primary on soft blue (selected chips)', colors.primary, colors.primarySoft],
    ['success text on success background', colors.success, colors.successBackground],
  ];
  it.each(textPairs)('%s is at least 4.5:1', (_name, fg, bg) => {
    expect(contrast(fg, bg)).toBeGreaterThanOrEqual(4.5);
  });

  it.each(Object.entries(statusColors))(
    'the %s status badge text is at least 4.5:1',
    (_status, tone) => {
      expect(contrast(tone.fg, tone.bg)).toBeGreaterThanOrEqual(4.5);
    },
  );

  // Borders and other non-text indicators: at least 3:1.
  const uiPairs: [string, string, string][] = [
    ['input and card borders', colors.border, colors.background],
    ['selected and focus borders', colors.primary, colors.background],
    ['warning border', colors.warningBorder, colors.warningBackground],
  ];
  it.each(uiPairs)('%s is at least 3:1', (_name, fg, bg) => {
    expect(contrast(fg, bg)).toBeGreaterThanOrEqual(3);
  });
});

describe('Controls have names for screen readers', () => {
  const files = sourceFiles();

  it('finds the source files', () => {
    expect(files.length).toBeGreaterThan(20);
  });

  it('labels every text input', () => {
    const missing: string[] = [];
    for (const file of files) {
      const source = readFileSync(file, 'utf8');
      for (const match of source.matchAll(/<TextInput\b/g)) {
        if (!openingTag(source, match.index ?? 0).includes('accessibilityLabel')) {
          missing.push(relative(SRC, file));
        }
      }
    }
    expect(missing).toEqual([]);
  });

  it('gives every pressable a role and a label', () => {
    const missing: string[] = [];
    for (const file of files) {
      const source = readFileSync(file, 'utf8');
      for (const match of source.matchAll(/<Pressable\b/g)) {
        const tag = openingTag(source, match.index ?? 0);
        if (!tag.includes('accessibilityRole') || !tag.includes('accessibilityLabel')) {
          missing.push(relative(SRC, file));
        }
      }
    }
    expect(missing).toEqual([]);
  });

  it('uses no text smaller than 13 points', () => {
    const small: string[] = [];
    for (const file of files) {
      for (const match of readFileSync(file, 'utf8').matchAll(/fontSize: (\d+)/g)) {
        if (Number(match[1]) < 13) small.push(`${relative(SRC, file)}: ${match[1]}`);
      }
    }
    expect(small).toEqual([]);
  });
});

describe('Information is not shown by colour alone', () => {
  it('writes every status as a word', async () => {
    for (const [status, label] of [
      ['submitted', 'Submitted'],
      ['in_progress', 'In progress'],
      ['closed', 'Closed'],
    ]) {
      await render(<StatusBadge status={status} />);
      expect(screen.getByText(label)).toBeOnTheScreen();
    }
  });
});

describe('Emergency boundary (RC-08)', () => {
  it('says the app does not contact emergency services and names 911', async () => {
    await render(<EmergencyNotice />);
    expect(screen.getByText('Not for emergencies')).toBeOnTheScreen();
    expect(screen.getByText(/does not contact emergency services/)).toBeOnTheScreen();
    expect(screen.getByText(/call 911/)).toBeOnTheScreen();
    // Announced as an alert (role checked on the box itself).
    const box = screen.toJSON() as { props: { accessibilityRole?: string } };
    expect(box.props.accessibilityRole).toBe('alert');
  });

  it('is read as one alert, heading first, including the 911 message (LS-35)', async () => {
    await render(<EmergencyNotice />);
    const box = screen.toJSON() as {
      props: { accessible?: boolean; accessibilityLabel?: string };
    };
    expect(box.props.accessible).toBe(true);
    expect(box.props.accessibilityLabel).toMatch(
      /^Not for emergencies\. LancerSnap does not contact emergency services\..*call 911/,
    );
  });

  it.each([
    'app/(app)/index.tsx',
    'app/(app)/report/new.tsx',
    'app/(app)/report/review.tsx',
    'app/(app)/report/submitted.tsx',
  ])('is shown on %s', (file) => {
    expect(readFileSync(join(SRC, file), 'utf8')).toMatch(/<EmergencyNotice \/>/);
  });
});

describe('States reach the web build (LS-24 defects D1, D3)', () => {
  // React Native Web 0.21 reads only aria-* props for state, so these must be
  // set as well as accessibilityState. (The native test renderer folds aria-*
  // into accessibilityState, so this is checked in the source; the web output
  // was checked in the browser's accessibility tree.)
  function pressableTags(file: string): string[] {
    const source = readFileSync(join(SRC, file), 'utf8');
    return [...source.matchAll(/<Pressable\b/g)].map((m) => openingTag(source, m.index ?? 0));
  }

  it('marks which option is selected with aria-checked', () => {
    for (const file of ['components/ChoiceList.tsx', 'app/(app)/report/location.tsx']) {
      expect(pressableTags(file).some((tag) => tag.includes('aria-checked={isSelected}'))).toBe(
        true,
      );
    }
  });

  it('marks busy and disabled buttons with aria-busy and aria-disabled', () => {
    const [tag] = pressableTags('components/Button.tsx');
    expect(tag).toContain('aria-busy={Boolean(busy)}');
    expect(tag).toContain('aria-disabled={inactive}');
  });

  it('never sets a checked state without aria-checked', () => {
    const missing: string[] = [];
    for (const file of sourceFiles()) {
      for (const tag of pressableTags(relative(SRC, file))) {
        if (tag.includes('checked:') && !tag.includes('aria-checked')) {
          missing.push(relative(SRC, file));
        }
      }
    }
    expect(missing).toEqual([]);
  });

  it('still renders the selected option as checked', async () => {
    await render(
      <ChoiceList
        label="Sort by"
        onSelect={() => undefined}
        options={[
          { value: 'priority', label: 'Priority' },
          { value: 'newest', label: 'Newest' },
        ]}
        selected="priority"
      />,
    );
    expect(screen.getByRole('radio', { name: 'Priority', checked: true })).toBeOnTheScreen();
    expect(screen.getByRole('radio', { name: 'Newest', checked: false })).toBeOnTheScreen();
  });
});

describe('Back buttons have real names (LS-24 defect D2)', () => {
  it('gives every screen a title, so no back button reads a route name', () => {
    const layout = readFileSync(join(SRC, 'app/(app)/_layout.tsx'), 'utf8');
    const screens = [...layout.matchAll(/<Stack\.Screen\b/g)].map((m) =>
      openingTag(layout, m.index ?? 0),
    );
    expect(screens.length).toBeGreaterThan(5);
    expect(screens.filter((tag) => !tag.includes('title:'))).toEqual([]);
  });
});
