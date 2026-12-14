import { SIZES } from '@/data/types';
import type { StringKey } from '@/i18n/strings';

type ClothesSize = (typeof SIZES)[number];

const CLOTHES_LABELS: Record<ClothesSize, StringKey> = {
  Small: 'sizeSmall',
  Medium: 'sizeMedium',
  Large: 'sizeLarge',
  XLarge: 'sizeXLarge',
};

// A size as the app shows it: "Large" in the app's language, or a shoe size's number ("42").
export function sizeLabel(size: string, t: (key: StringKey) => string): string {
  return size in CLOTHES_LABELS ? t(CLOTHES_LABELS[size as ClothesSize]) : size;
}
