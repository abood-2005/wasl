import { Platform } from 'react-native';

// iOS 26 and later: the top bar is see-through glass and pages are drawn under it. A page that
// uses this sets the bar to transparent and moves its own content down by the bar's height
// (useHeaderHeight), so it starts below the bar however the app is run (Expo Go or a build), and
// scrolls under the glass. Older iOS and Android keep the normal bar.
export const glassHeader = Platform.OS === 'ios' && Number.parseInt(String(Platform.Version), 10) >= 26;
