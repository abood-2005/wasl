import type { StringKey } from '@/i18n/strings';

// The colours a product can come in, the same list as the API's (backend/store_helpers.py
// COLORS) and the seller site's. The seller chooses them; the app shows only those in stock.
export const COLORS = [
  'Black',
  'White',
  'Grey',
  'Beige',
  'Brown',
  'Red',
  'Pink',
  'Orange',
  'Yellow',
  'Green',
  'Olive',
  'Blue',
  'Navy',
  'Purple',
  'Gold',
  'Silver',
  'Multicolour',
] as const;
export type Color = (typeof COLORS)[number];

// Each colour's swatch. Multicolour has none: its swatch is drawn in four colours.
export const COLOR_SWATCHES: Record<Color, string | null> = {
  Black: '#111111',
  White: '#FFFFFF',
  Grey: '#9CA3AF',
  Beige: '#E8D9BF',
  Brown: '#7B4B2A',
  Red: '#D62828',
  Pink: '#F4A6C0',
  Orange: '#F28C28',
  Yellow: '#F5D33B',
  Green: '#2E8B57',
  Olive: '#6B7A2E',
  Blue: '#2F6FDE',
  Navy: '#1F2A5A',
  Purple: '#7A4FB5',
  Gold: '#C9A43B',
  Silver: '#C0C4CC',
  Multicolour: null,
};

export const COLOR_LABELS: Record<Color, StringKey> = {
  Black: 'colorBlack',
  White: 'colorWhite',
  Grey: 'colorGrey',
  Beige: 'colorBeige',
  Brown: 'colorBrown',
  Red: 'colorRed',
  Pink: 'colorPink',
  Orange: 'colorOrange',
  Yellow: 'colorYellow',
  Green: 'colorGreen',
  Olive: 'colorOlive',
  Blue: 'colorBlue',
  Navy: 'colorNavy',
  Purple: 'colorPurple',
  Gold: 'colorGold',
  Silver: 'colorSilver',
  Multicolour: 'colorMulticolour',
};

export function isColor(value: unknown): value is Color {
  return typeof value === 'string' && (COLORS as readonly string[]).includes(value);
}
