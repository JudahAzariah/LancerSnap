/**
 * Manual review (LS-17; RC-02, RC-03, RC-10). For administrators and staff on
 * the manual-review team; the backend enforces who may see and act.
 */
import { apiFetch, apiPost } from '@/lib/api';

export type ReviewReason =
  | 'ai_failed'
  | 'ai_unavailable'
  | 'uncertain'
  | 'no_category'
  | 'no_matching_rule'
  // LS-30: the bounded decision layer.
  | 'decision_unavailable'
  | 'decision_failed'
  | 'decision_no_category'
  | 'models_disagree'
  | 'low_confidence'
  | 'insufficient_evidence'
  | 'conflicting_evidence';

export type ReviewItem = {
  id: string;
  reference_code: string;
  status: string;
  location_name: string;
  note: string | null;
  created_at: string;
  review_reason: ReviewReason;
  team_name: string | null;
  ai: {
    processing_status: 'pending' | 'succeeded' | 'failed';
    category: string | null;
    uncertainty_reason: string | null;
    error: string | null;
  } | null;
};

export type Option = { id: string; name: string };

const REASONS: Record<ReviewReason, string> = {
  ai_failed: 'The AI analysis failed.',
  ai_unavailable: 'There is no AI analysis for this report.',
  uncertain: 'The AI was not sure about this report.',
  no_category: 'The AI suggested no category.',
  no_matching_rule: 'No routing rule matches the suggested category.',
  decision_unavailable: 'No category check was made, so it was not routed automatically.',
  decision_failed: 'The category check could not be completed.',
  decision_no_category: 'The category check found no category that fits.',
  models_disagree: 'The AI and the category check chose different categories.',
  low_confidence: 'The category check was not confident enough.',
  insufficient_evidence: 'The photo does not show enough to identify the issue.',
  conflicting_evidence: 'The photo and the note seem to describe different issues.',
};

export function reviewReasonText(reason: string): string {
  return REASONS[reason as ReviewReason] ?? 'It needs a person to review it.';
}

export async function fetchReviewQueue(): Promise<{
  items: ReviewItem[];
  categories: Option[];
  teams: Option[];
}> {
  const [items, categories, teams] = await Promise.all([
    apiFetch<ReviewItem[]>('/review-queue'),
    apiFetch<Option[]>('/categories'),
    apiFetch<Option[]>('/teams'),
  ]);
  return { items, categories, teams };
}

export function routeReport(reportId: string, categoryId: string, teamId: string): Promise<unknown> {
  return apiPost(`/reports/${encodeURIComponent(reportId)}/route`, {
    category_id: categoryId,
    team_id: teamId,
  });
}

/** Send a report for AI analysis again (LS-11). */
export function retryAnalysis(reportId: string): Promise<unknown> {
  return apiPost(`/reports/${encodeURIComponent(reportId)}/analysis`, {});
}
