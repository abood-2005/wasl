import { Image } from 'expo-image';
import { StatusBar } from 'expo-status-bar';
import { useEffect, useRef, useState } from 'react';
import { Animated, Easing, StyleSheet } from 'react-native';

import { isOpeningReady, markOpeningShown, onOpeningChange } from '@/utils/opening-gate';

// The same color as the phone's own loading screen (the splash in app.json),
// so in a real build the two look like one screen.
const BACKGROUND = '#60544D';
// The same as `imageWidth` in app.json's splash settings.
const LOGO_WIDTH = 300;
// splash-icon.png is 1339 × 1000.
const LOGO_RATIO = 1339 / 1000;
// The logo stays at least this long, so it never just flashes,
const MIN_TIME = 700;
// and at most this long, so a slow connection never keeps anyone waiting on it.
const MAX_TIME = 3000;
const FADE = 450;

// The Mooda screen shown when the app opens. It stays until the saved data and Home's first
// products are ready (within the times above), then the logo grows a little while the whole
// screen fades away into Home. Drawn over everything, then removed.
export default function OpeningScreen() {
  const [done, setDone] = useState(false);
  const [fade] = useState(() => new Animated.Value(1));
  const [grow] = useState(() => new Animated.Value(1));

  useEffect(() => {
    let opened = false;
    let minPassed = false;

    function open() {
      if (opened) return;
      opened = true;
      Animated.parallel([
        Animated.timing(fade, { toValue: 0, duration: FADE, easing: Easing.in(Easing.quad), useNativeDriver: true }),
        Animated.timing(grow, { toValue: 1.12, duration: FADE, easing: Easing.out(Easing.quad), useNativeDriver: true }),
      ]).start(() => {
        setDone(true);
        markOpeningShown();
      });
    }

    function openIfReady() {
      if (minPassed && isOpeningReady()) open();
    }

    const stopListening = onOpeningChange(openIfReady);
    const minTimer = setTimeout(() => {
      minPassed = true;
      openIfReady();
    }, MIN_TIME);
    const maxTimer = setTimeout(open, MAX_TIME);

    return () => {
      stopListening();
      clearTimeout(minTimer);
      clearTimeout(maxTimer);
    };
  }, [fade, grow]);

  if (done) {
    return null;
  }

  return (
    <Animated.View style={[styles.screen, { opacity: fade }]}>
      <StatusBar style="light" />
      <Animated.View style={{ transform: [{ scale: grow }] }}>
        <Image
          source={require('@/assets/images/splash-icon.png')}
          contentFit="contain"
          accessibilityLabel="Mooda"
          style={styles.logo}
        />
      </Animated.View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  screen: {
    position: 'absolute',
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: BACKGROUND,
  },
  logo: {
    width: LOGO_WIDTH,
    height: LOGO_WIDTH / LOGO_RATIO,
  },
});