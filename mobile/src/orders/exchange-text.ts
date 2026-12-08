import { COLOR_LABELS, isColor } from '@/data/colors';
import type { Size } from '@/data/types';
import type { StringKey } from '@/i18n/strings';

const SIZE_LABELS: Record<Size, StringKey> = {
  Small: 'sizeSmall',
  Medium: 'sizeMedium',
  Large: 'sizeLarge',
  XLarge: 'sizeXLarge',
};

// "Black · Large", "Large", "Black", or "One size", in the app's language.
export function choiceLabel(size: string | null, color: string | null, t: (key: StringKey) => string): string {
  const parts = [
    color ? (isColor(color) ? t(COLOR_LABELS[color]) : color) : null,
    size ? (size in SIZE_LABELS ? t(SIZE_LABELS[size as Size]) : size) : null,
  ].filter(Boolean);
  return parts.length ? parts.join(' · ') : t('oneSize');
}
