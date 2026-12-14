import { COLOR_LABELS, isColor } from '@/data/colors';
import { sizeLabel } from '@/data/size-labels';
import type { StringKey } from '@/i18n/strings';

// "Black · Large", "Large", "Black", or "One size", in the app's language.
export function choiceLabel(size: string | null, color: string | null, t: (key: StringKey) => string): string {
  const parts = [
    color ? (isColor(color) ? t(COLOR_LABELS[color]) : color) : null,
    size ? sizeLabel(size, t) : null,
  ].filter(Boolean);
  return parts.length ? parts.join(' · ') : t('oneSize');
}
