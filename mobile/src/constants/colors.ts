export type Palette = {
  background: string;
  card: string;
  text: string;
  muted: string;
  border: string;
  tint: string;
};

export const palettes: Record<'light' | 'dark', Palette> = {
  light: {
    background: '#FFFFFF',
    card: '#F4F6F8',
    text: '#11181C',
    muted: '#687076',
    border: '#E2E8F0',
    tint: '#208AEF',
  },
  dark: {
    background: '#0F1418',
    card: '#1A2127',
    text: '#ECEDEE',
    muted: '#9BA1A6',
    border: '#2A3238',
    tint: '#4AA3F5',
  },
};