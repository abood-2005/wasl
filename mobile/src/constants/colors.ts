// The app's colors, from the Reseda / Van Dyke / Isabelline / Pink Lavender palette.
// Taupe, the same as the Mooda wordmark: buttons, prices and links.
export const BRAND = '#9C8C7B';
// Reseda green: the Home section boxes, in light and dark mode (their text is white).
export const SECTION = '#6D6943';
// Sand: the border around the product photos on the product page, in light and dark mode.
export const PHOTO_BORDER = '#EAE1CA';
// A little shadow under Home's boxes: the banners, Recently viewed and the product rows
// (Trending this month, Sale, From stores you saved, New arrivals). Only 4 points lower than
// the box and blurred wide, so it shows on every side, a little more at the bottom.
export const SOFT_SHADOW = '0px 4px 20px rgba(0, 0, 0, 0.22)';
// The same shadow, darker, for the green section boxes (Recently viewed and the product rows):
// next to dark green a light shadow hardly shows, so they get more to look like the banners.
export const SECTION_SHADOW = '0px 6px 24px rgba(0, 0, 0, 0.38)';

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
    tint: BRAND,
    accent: '#C8A1B1',
    star: '#D9B456',
    danger: '#F2726A',
  },
};