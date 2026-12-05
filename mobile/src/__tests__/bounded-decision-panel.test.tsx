/**
 * LS-30: the staff AI panel keeps AI-generated text apart from observed
 * evidence and shows the bounded category check as decision evidence.
 */
import { render, screen } from '@testing-library/react-native';

import { AiAnalysisPanel } from '@/components/AiAnalysisPanel';
import { type Analysis, type BoundedDecision, fetchAnalysis } from '@/report/tracking';
import { reviewReasonText } from '@/review/review';

jest.mock('@/lib/supabase', () => ({ supabase: null }));
jest.mock('@/report/tracking', () => ({ fetchAnalysis: jest.fn() }));

const getAnalysis = jest.mocked(fetchAnalysis);

const FACILITIES = { id: 'c-1', name: 'Facilities / maintenance issue' };
const IT = { id: 'c-2', name: 'IT / technology problem' };

const DECISION: BoundedDecision = {
  processing_status: 'succeeded',
  error: null,
  provider: 'typesafe-jev',
  model: 'jev-1.14.0',
  chosen_label: FACILITIES.name,
  chosen_category: FACILITIES,
  probability: 0.92,
  evidence_sufficient: 0.95,
  evidence_consistent: 0.9,
  outcome: 'auto_route',
  outcome_reason: null,
};

const ANALYSIS: Analysis = {
  id: 'a-1',
  processing_status: 'succeeded',
  category: FACILITIES,
  summary: 'The floor charging station is completely broken.',
  details: ['Reported as not working'],
  visible_evidence: ['A floor outlet cover appears open', 'Cables appear exposed'],
  photo_quality: 'clear',
  note_agreement: 'agrees',
  priority: 'high',
  potential_safety_hazard: true,
  confidence: 0.8,
  uncertain: false,
  uncertainty_reason: null,
  error: null,
  created_at: '2026-12-03T10:00:00Z',
  completed_at: '2026-12-03T10:00:05Z',
  decision: DECISION,
};

async function show(analysis: Analysis) {
  getAnalysis.mockResolvedValue(analysis);
  await render(<AiAnalysisPanel reportId="r-1" />);
  await screen.findByText('AI analysis (suggestion only)');
  await screen.findByText(/Suggested category/);
}

describe('AI panel: evidence apart from generated text', () => {
  it('labels the summary as AI-generated and unchecked', async () => {
    await show(ANALYSIS);
    expect(screen.getByText('AI-generated summary')).toBeTruthy();
    expect(screen.getByText(/Written by AI and not checked/)).toBeTruthy();
    expect(screen.queryByText('Summary')).toBeNull();
  });

  it('lists what the photo appears to show, separately', async () => {
    await show(ANALYSIS);
    expect(screen.getByText('What the photo appears to show (AI-observed)')).toBeTruthy();
    expect(screen.getByText('• A floor outlet cover appears open')).toBeTruthy();
    expect(
      screen.getByText(/The AI judged the photo clear\. The note matches the photo\./),
    ).toBeTruthy();
  });

  it('works for older analyses without evidence fields', async () => {
    const { visible_evidence, photo_quality, note_agreement, ...older } = ANALYSIS;
    void [visible_evidence, photo_quality, note_agreement];
    await show({ ...older, decision: null });
    expect(screen.queryByText('What the photo appears to show (AI-observed)')).toBeNull();
    expect(screen.getByText(/No category check was made/)).toBeTruthy();
  });
});

describe('AI panel: the bounded category check', () => {
  it('shows an agreeing check that allowed automatic routing', async () => {
    await show(ANALYSIS);
    expect(screen.getByText('Category check (bounded choice)')).toBeTruthy();
    expect(screen.getByText(/92%\) — agrees with the AI/)).toBeTruthy();
    expect(screen.getByText('Allowed automatic routing by the routing rules.')).toBeTruthy();
  });

  it('shows a disagreeing check and why it went to manual review', async () => {
    await show({
      ...ANALYSIS,
      decision: {
        ...DECISION,
        chosen_label: IT.name,
        chosen_category: IT,
        probability: 0.61,
        outcome: 'manual_review',
        outcome_reason: 'models_disagree',
      },
    });
    expect(screen.getByText(/61%\) — differs from the AI/)).toBeTruthy();
    expect(
      screen.getByText(`Sent to manual review: ${reviewReasonText('models_disagree')}`),
    ).toBeTruthy();
  });

  it('says plainly when the check failed', async () => {
    await show({
      ...ANALYSIS,
      decision: {
        ...DECISION,
        processing_status: 'failed',
        error: 'timeout',
        chosen_label: null,
        chosen_category: null,
        probability: null,
        outcome: 'manual_review',
        outcome_reason: 'decision_failed',
      },
    });
    expect(screen.getByText('✕ Category check failed')).toBeTruthy();
    expect(screen.getByText(/sent to manual review/)).toBeTruthy();
  });

  it('shows no check for an uncertain analysis, which is never checked', async () => {
    await show({ ...ANALYSIS, uncertain: true, uncertainty_reason: 'Blurry.', decision: null });
    expect(screen.queryByText(/Category check/)).toBeNull();
    expect(screen.queryByText(/No category check was made/)).toBeNull();
  });
});

describe('review reasons for the bounded decision', () => {
  it.each([
    'decision_unavailable',
    'decision_failed',
    'decision_no_category',
    'models_disagree',
    'low_confidence',
    'insufficient_evidence',
    'conflicting_evidence',
  ])('%s has its own plain-language reason', (reason) => {
    expect(reviewReasonText(reason)).not.toBe('It needs a person to review it.');
  });
});
