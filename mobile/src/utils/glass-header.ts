import { useHeaderHeight } from 'expo-router/react-navigation';
import { Platform } from 'react-native';

// iOS 26 and later: the top bar is see-through glass and pages are drawn under it. Every page
// with a top bar has it transparent there (app/_layout.tsx) and moves its own content down by the
// bar's height, so it starts below the bar however the app is run (Expo Go or a build), and
// scrolls under the glass. Older iOS and Android keep the normal bar.
export const glassHeader = Platform.OS === 'ios' && Number.parseInt(String(Platform.Version), 10) >= 26;

// How far a page's content moves down to start below the glass bar: the bar's height on iOS 26
// and later, 0 elsewhere. Add it to the content's top padding.
export function useGlassTop(): number {
  const headerHeight = useHeaderHeight();
  return glassHeader ? headerHeight : 0;
}
