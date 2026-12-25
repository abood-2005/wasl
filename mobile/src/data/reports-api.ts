import AsyncStorage from '@react-native-async-storage/async-storage';

import { apiSend } from '@/data/api-client';

// Reporting a review or an answer of the assistant to Mooda (backend/content_reports.py).

export type ReviewReason = 'offensive' | 'photo' | 'private' | 'spam' | 'other';
export type AnswerReason = 'offensive' | 'unsafe' | 'wrong' | 'other';

const LONGEST_QUESTION = 2000;
const LONGEST_ANSWER = 8000;

// `hidePerson` (signed-in customers): never show this person's reviews to me again. The answer
// says whether that was done; it can't be for someone who deleted their account.
export async function reportReview(
  productId: string,
  reviewId: string,
  reason: ReviewReason,
  hidePerson: boolean,
  token?: string,
): Promise<{ personHidden: boolean }> {
  const answer = await apiSend<{ personHidden: boolean }>('/api/customer/reviews/report', {
    method: 'POST',
    body: { productId, reviewId, reason, hidePerson },
    token,
  });
  return { personHidden: answer?.personHidden === true };
}

export async function showHiddenPeople(token: string): Promise<void> {
  await apiSend('/api/customer/hidden-reviewers', { method: 'DELETE', token });
}

export async function reportAnswer(
  token: string,
  reason: AnswerReason,
  question: string,
  answer: string,
): Promise<void> {
  await apiSend('/api/customer/ai/report', {
    method: 'POST',
    body: { reason, question: question.slice(0, LONGEST_QUESTION), answer: answer.slice(0, LONGEST_ANSWER) },
    token,
  });
}

// The reviews reported on this phone: not shown on it again, while Mooda looks at them.
const REPORTED_KEY = 'mooda.reportedReviews';
const KEPT = 300;

export async function readReportedReviews(): Promise<string[]> {
  try {
    const saved: unknown = JSON.parse((await AsyncStorage.getItem(REPORTED_KEY)) ?? '[]');
    return Array.isArray(saved) ? saved.filter((key): key is string => typeof key === 'string') : [];
  } catch {
    return [];
  }
}

export function reviewKey(productId: string, reviewId: string): string {
  return `${productId}/${reviewId}`;
}

export async function rememberReportedReview(key: string): Promise<void> {
  const saved = await readReportedReviews();
  if (saved.includes(key)) return;
  await AsyncStorage.setItem(REPORTED_KEY, JSON.stringify([...saved, key].slice(-KEPT))).catch(() => {});
}
