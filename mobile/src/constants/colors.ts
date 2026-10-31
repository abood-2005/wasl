// The app's colors, from the Reseda / Van Dyke / Isabelline / Pink Lavender palette.
// Van Dyke brown: buttons, prices and links (the light `tint`).
export const BRAND = '#48372F';
// Reseda green: the Home section boxes, in light and dark mode (their text is white).
export const SECTION = '#6D6943';

export type Palette = {
  // Screen background, behind the cards.
  background: string;
  // Cards, the tab bar and buttons that sit on the background.
  card: string;
  // The soft box behind product photos and selected tabs.
  surface: string;
  text: string;
  muted: string;
  border: string;
  // The brand color: buttons, links and prices.
  tint: string;
  // Pink lavender: the saved heart.
  accent: string;
  star: string;
  // Errors and warnings such as "Only 2 left".
  danger: string;
};

export const palettes: Record<'light' | 'dark', Palette> = {
  light: {
    background: '#F4F3EE',
    card: '#FFFFFF',
    surface: '#EAE7DF',
    text: '#33261F',
    muted: '#7D726B',
    border: '#E4E0D6',
    tint: BRAND,
    accent: '#C8A1B1',
    star: '#C9A23F',
    danger: '#B3261E',
  },
  dark: {
    background: '#1A1512',
    card: '#251E1A',
    surface: '#2F2621',
    text: '#F4F3EE',
    muted: '#A89D95',
    border: '#3A2F29',
    // A lighter Van Dyke, because the dark brown disappears on black.
    tint: '#8E6F62',
    accent: '#C8A1B1',
    star: '#D9B456',
    danger: '#F2726A',
  },
};