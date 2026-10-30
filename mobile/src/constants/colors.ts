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
  // Wasl green, the same as the seller and admin sites.
  tint: string;
  star: string;
};

export const palettes: Record<'light' | 'dark', Palette> = {
  light: {
    background: '#F3F4F2',
    card: '#FFFFFF',
    surface: '#E9ECE8',
    text: '#141A17',
    muted: '#6A736E',
    border: '#E0E4DF',
    tint: '#116E54',
    star: '#F0A400',
  },
  dark: {
    background: '#0D110F',
    card: '#181D1A',
    surface: '#222824',
    text: '#EDF1EE',
    muted: '#9AA49F',
    border: '#2B322E',
    tint: '#34A57F',
    star: '#F5B829',
  },
};