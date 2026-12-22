import AsyncStorage from '@react-native-async-storage/async-storage';
import { useEffect, useRef, useState, type ComponentRef } from 'react';
import { AccessibilityInfo, Animated, Easing, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import Svg, { Path } from 'react-native-svg';

import type { StringKey } from '@/i18n/strings';
import { useSettings } from '@/settings/settings-context';
import { tapFeedback } from '@/utils/haptics';
import { isOpeningShown, onOpeningChange } from '@/utils/opening-gate';

// The short tour shown the first time the app opens, before signing in: the screen dims, a
// clear circle moves from one important part of the app to the next with a pulsing ring around
// it, and a small caption says what that part does. Shown once; finishing or skipping it ends it.

export type TourStop = 'product' | 'heart' | 'filters' | 'assistant' | 'search' | 'favorites' | 'cart' | 'profile';

// In this order. A part that isn't on screen (no products yet, the assistant switched off) is skipped.
const STOPS: { id: TourStop; text: StringKey }[] = [
  { id: 'product', text: 'tourProduct' },
  { id: 'heart', text: 'tourHeart' },
  { id: 'filters', text: 'tourFilters' },
  { id: 'assistant', text: 'tourAssistant' },
  { id: 'search', text: 'tourSearch' },
  { id: 'favorites', text: 'tourFavorites' },
  { id: 'cart', text: 'tourCart' },
  { id: 'profile', text: 'tourProfile' },
];

const DONE_KEY = 'tour.done';
const DIM = 'rgba(20, 14, 11, 0.74)';
const MOVE = 480;
// After the opening screen has faded, so Home is seen for a moment first.
const START_DELAY = 500;
// The longest wait for Home's first products; without them the tour starts at the filters.
const PRODUCTS_WAIT = 4000;
// Room kept free at the bottom for the floating tab bar, and at the top for the status bar.
const BOTTOM_ROOM = 110;
const TOP_ROOM = 60;
// How long a scroll into view takes before the part is measured again.
const SCROLL_WAIT = 450;

// The parts of the app the tour points at, put here by the screens that draw them.
type Target = ComponentRef<typeof View>;
const targets = new Map<TourStop, Target>();
const callbacks = new Map<TourStop, (view: Target | null) => void>();

// `ref={tourTarget('filters')}` on the part the tour should point at.
export function tourTarget(id: TourStop) {
  let callback = callbacks.get(id);
  if (!callback) {
    callback = (view: Target | null) => {
      if (view) targets.set(id, view);
      else targets.delete(id);
    };
    callbacks.set(id, callback);
  }
  return callback;
}

// Home lends the tour its list, so a part low on Home can be scrolled into view.
type Scroller = { by: (distance: number) => void; top: () => void };
let scroller: Scroller | null = null;

export function tourScroller(next: Scroller | null) {
  scroller = next;
}

type Spot = { cx: number; cy: number; r: number };

function measure(id: TourStop): Promise<Spot | null> {
  const view = targets.get(id);
  if (!view) return Promise.resolve(null);
  return new Promise((resolve) => {
    // A view that is gone answers never; don't wait for it.
    const timer = setTimeout(() => resolve(null), 500);
    view.measureInWindow((x, y, width, height) => {
      clearTimeout(timer);
      if (!width || !height) {
        resolve(null);
        return;
      }
      resolve({ cx: x + width / 2, cy: y + height / 2, r: Math.max(30, Math.max(width, height) / 2 + 10) });
    });
  });
}

function wait(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// Measured again until it stops moving (Home's banners arrive after its products).
async function measureSettled(id: TourStop): Promise<Spot | null> {
  let last = await measure(id);
  for (let round = 0; last && round < 6; round += 1) {
    await wait(200);
    const now = await measure(id);
    if (!now) return null;
    const moved = Math.abs(now.cx - last.cx) + Math.abs(now.cy - last.cy) + Math.abs(now.r - last.r);
    last = now;
    if (moved < 2) break;
  }
  return last;
}

// The dimmed screen with a round hole: the whole screen, then the circle drawn the other way.
function dimPath(width: number, height: number, { cx, cy, r }: Spot) {
  return (
    `M0 0H${width}V${height}H0Z ` +
    `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${r * 2} 0a${r} ${r} 0 1 0 ${-r * 2} 0Z`
  );
}

export default function FirstTour() {
  const { colors, t } = useSettings();
  const { width, height } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const [stops, setStops] = useState<{ id: TourStop; text: StringKey }[] | null>(null);
  const [index, setIndex] = useState(0);
  const [spot, setSpot] = useState<Spot | null>(null);
  const [reduceMotion, setReduceMotion] = useState(false);
  const [screen] = useState(() => new Animated.Value(0));
  const [caption] = useState(() => new Animated.Value(0));
  const [pulse] = useState(() => new Animated.Value(0));
  const [move] = useState(() => new Animated.Value(1));
  // Two rings, the second half a beat behind the first.
  const [rings] = useState(() => [
    pulse.interpolate({ inputRange: [0, 1], outputRange: [0, 1] }),
    Animated.modulo(Animated.add(pulse, 0.5), 1).interpolate({ inputRange: [0, 1], outputRange: [0, 1] }),
  ]);
  const from = useRef<Spot | null>(null);
  const to = useRef<Spot | null>(null);
  const busy = useRef(false);

  // Start once, the first time: after the opening screen and once Home has its products.
  useEffect(() => {
    let current = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then((on) => current && setReduceMotion(on))
      .catch(() => {});

    async function start() {
      const done = await AsyncStorage.getItem(DONE_KEY).catch(() => '1');
      if (done || !current) return;
      await new Promise<void>((resolve) => {
        if (isOpeningShown()) {
          resolve();
          return;
        }
        const stop = onOpeningChange(() => {
          if (isOpeningShown()) {
            stop();
            resolve();
          }
        });
      });
      await wait(START_DELAY);
      for (let waited = 0; !targets.has('product') && waited < PRODUCTS_WAIT; waited += 250) {
        await wait(250);
      }
      if (!current) return;
      const shown = STOPS.filter((stop) => targets.has(stop.id));
      if (shown.length > 0) setStops(shown);
    }

    start();
    return () => {
      current = false;
    };
  }, []);

  // The ring keeps pulsing out from the circle while the tour is open.
  useEffect(() => {
    if (!stops || reduceMotion) return;
    const loop = Animated.loop(
      Animated.timing(pulse, { toValue: 1, duration: 1400, easing: Easing.out(Easing.quad), useNativeDriver: true }),
    );
    loop.start();
    return () => loop.stop();
  }, [stops, reduceMotion, pulse]);

  // The circle glides from one part to the next.
  useEffect(() => {
    const id = move.addListener(({ value }) => {
      const a = from.current;
      const b = to.current;
      if (!b) return;
      if (!a) {
        setSpot(b);
        return;
      }
      setSpot({ cx: a.cx + (b.cx - a.cx) * value, cy: a.cy + (b.cy - a.cy) * value, r: a.r + (b.r - a.r) * value });
    });
    return () => move.removeListener(id);
  }, [move]);

  // Show stop number `next` (skipping any that can't be measured), or end the tour.
  async function show(next: number, list: { id: TourStop; text: StringKey }[]) {
    if (busy.current) return;
    busy.current = true;
    let at = next;
    let found: Spot | null = null;
    while (at < list.length && !found) {
      found = await inView(list[at].id);
      if (!found) at += 1;
    }
    if (!found) {
      busy.current = false;
      finish();
      return;
    }

    const first = to.current === null;
    // The first circle opens from a big one around the same place.
    from.current = first ? { ...found, r: Math.hypot(width, height) } : (to.current ?? found);
    to.current = found;
    setIndex(at);
    move.setValue(0);
    caption.setValue(0);
    const duration = reduceMotion ? 0 : MOVE;
    Animated.parallel([
      Animated.timing(move, { toValue: 1, duration, easing: Easing.bezier(0.23, 1, 0.32, 1), useNativeDriver: false }),
      Animated.timing(screen, { toValue: 1, duration: first ? duration : 0, useNativeDriver: true }),
    ]).start(() => {
      Animated.timing(caption, { toValue: 1, duration: reduceMotion ? 0 : 220, useNativeDriver: true }).start();
      busy.current = false;
    });
  }

  // Where a part is once it can be seen whole: scrolled into view on Home when it is under
  // the tab bar or off the screen; null when it still can't be seen (that stop is skipped).
  async function inView(id: TourStop): Promise<Spot | null> {
    const top = insets.top + TOP_ROOM;
    const bottom = height - insets.bottom - BOTTOM_ROOM;
    const fits = (spot: Spot) => spot.cy - spot.r >= top - 20 && spot.cy + spot.r <= bottom + 20;
    let spot = await measureSettled(id);
    if (spot && !fits(spot) && scroller && (id === 'product' || id === 'heart')) {
      // The part a little above the middle of the free space.
      scroller.by(spot.cy - (top + (bottom - top) * 0.4));
      await wait(SCROLL_WAIT);
      spot = await measureSettled(id);
    }
    return spot && fits(spot) ? spot : null;
  }

  useEffect(() => {
    if (stops) show(0, stops);
    // Runs once, when the stops are known.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stops]);

  function next() {
    if (!stops || busy.current) return;
    tapFeedback();
    show(index + 1, stops);
  }

  function finish() {
    AsyncStorage.setItem(DONE_KEY, '1').catch(() => {});
    // Home back at its top, as it was before the tour.
    scroller?.top();
    Animated.timing(screen, { toValue: 0, duration: reduceMotion ? 0 : 250, useNativeDriver: true }).start(() =>
      setStops(null),
    );
  }

  if (!stops || !spot) return null;

  const stop = stops[index];
  const last = index === stops.length - 1;
  const ringSize = spot.r * 2;
  // The caption sits under a part in the top half of the screen, and over one in the bottom half.
  const captionPlace = spot.cy < height / 2 ? { top: spot.cy + spot.r + 18 } : { bottom: height - (spot.cy - spot.r) + 18 };

  return (
    <Animated.View style={[StyleSheet.absoluteFill, { opacity: screen }]} accessibilityViewIsModal>
      <Pressable style={StyleSheet.absoluteFill} onPress={next} accessible={false}>
        <Svg width={width} height={height}>
          <Path d={dimPath(width, height, spot)} fill={DIM} fillRule="evenodd" />
        </Svg>
      </Pressable>

      {/* Two rings, half a beat apart, grow out from the circle and fade. */}
      {rings.map((ring, number) => (
        <Animated.View
          key={number}
          pointerEvents="none"
          style={[
            styles.ring,
            {
              left: spot.cx - spot.r,
              top: spot.cy - spot.r,
              width: ringSize,
              height: ringSize,
              borderRadius: spot.r,
              opacity: ring.interpolate({ inputRange: [0, 1], outputRange: [0.9, 0] }),
              transform: [{ scale: ring.interpolate({ inputRange: [0, 1], outputRange: [1, 1.4] }) }],
            },
          ]}
        />
      ))}

      <Animated.View
        style={[
          styles.caption,
          captionPlace,
          {
            backgroundColor: colors.card,
            opacity: caption,
            transform: [{ translateY: caption.interpolate({ inputRange: [0, 1], outputRange: [8, 0] }) }],
          },
        ]}>
        <Text accessibilityLiveRegion="polite" style={[styles.captionText, { color: colors.text }]}>
          {t(stop.text)}
        </Text>
        <View style={styles.captionBottom}>
          <View style={styles.dots}>
            {stops.map((item, dot) => (
              <View
                key={item.id}
                style={[styles.dot, { backgroundColor: dot === index ? colors.tint : colors.border }]}
              />
            ))}
          </View>
          {!last && (
            <Pressable onPress={finish} hitSlop={8} accessibilityRole="button">
              <Text style={[styles.skip, { color: colors.muted }]}>{t('tourSkip')}</Text>
            </Pressable>
          )}
          <Pressable
            onPress={next}
            accessibilityRole="button"
            accessibilityHint={t('tourStep').replace('{n}', String(index + 1)).replace('{total}', String(stops.length))}
            style={[styles.next, { backgroundColor: colors.tint }]}>
            <Text style={styles.nextText}>{last ? t('tourDone') : t('tourNext')}</Text>
          </Pressable>
        </View>
      </Animated.View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  ring: {
    position: 'absolute',
    borderWidth: 2,
    borderColor: '#FFFFFF',
  },
  caption: {
    position: 'absolute',
    left: 20,
    right: 20,
    gap: 14,
    padding: 16,
    borderRadius: 20,
    boxShadow: '0px 10px 30px rgba(0, 0, 0, 0.25)',
  },
  captionText: {
    fontSize: 16,
    fontWeight: '600',
    lineHeight: 22,
    textAlign: 'left',
  },
  captionBottom: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
  },
  dots: {
    flex: 1,
    flexDirection: 'row',
    gap: 5,
  },
  dot: {
    width: 6,
    height: 6,
    borderRadius: 3,
  },
  skip: {
    fontSize: 15,
    fontWeight: '600',
  },
  next: {
    height: 38,
    justifyContent: 'center',
    paddingHorizontal: 18,
    borderRadius: 19,
  },
  nextText: {
    color: '#FFFFFF',
    fontSize: 15,
    fontWeight: '700',
  },
});
