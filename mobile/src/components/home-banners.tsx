import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router, useFocusEffect, type Href } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, Animated, FlatList, Pressable, StyleSheet, Text, View } from 'react-native';

import { SOFT_SHADOW } from '@/constants/colors';
import type { Banner } from '@/data/products-api';
import { useSettings } from '@/settings/settings-context';

const GAP = 10;
// Home's space on each side. The row reaches the screen's edges (with this space inside it),
// so the banners' shadow isn't cut off at the sides.
const SIDE = 16;
// Room around the banners for their whole shadow (SOFT_SHADOW reaches about 24 points below);
// without it the sideways row cuts the shadow off in a straight line.
const SHADOW_ROOM = 28;
// Banners are 2 to 1, as the admin site asks for (1200 x 600).
const ASPECT = 2;
// With two or more banners, the next one slides in after this long (and the first after the last).
const AUTO_NEXT_MS = 4000;
// The dots under the banners: the one shown is a wider pill in the main color.
const DOT = 6;
const DOT_SHOWN = 18;
// The "Shop now" pill: white with dark text, readable on any picture, light or dark mode.
const PILL_TEXT = '#33261F';

type Props = {
  banners: Banner[];
  // How wide one banner is: the screen minus Home's side spaces.
  width: number;
};

// The pictures at the top of Home, such as "Eid collection" (added on the admin site's
// Banners page). They move on by themselves every 4 seconds; swipe sideways to move yourself.
// A tap opens a store's page, a Home section or an event.
export default function HomeBanners({ banners, width }: Props) {
  const { colors, isRTL, language, t } = useSettings();
  const [shown, setShown] = useState(0);
  const listRef = useRef<FlatList<Banner>>(null);
  // How far the row has scrolled, so the dots follow it as it moves (a swipe or by itself).
  const [scrollX] = useState(() => new Animated.Value(0));
  // Moving on by themselves waits while a finger is on them, while another page covers Home,
  // and stops for people who turned on Reduce Motion.
  const [dragging, setDragging] = useState(false);
  const [focused, setFocused] = useState(true);
  const [reduceMotion, setReduceMotion] = useState(false);
  useFocusEffect(
    useCallback(() => {
      setFocused(true);
      return () => setFocused(false);
    }, []),
  );
  useEffect(() => {
    let current = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then((on) => {
        if (current) setReduceMotion(on);
      })
      .catch(() => {});
    const listener = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduceMotion);
    return () => {
      current = false;
      listener.remove();
    };
  }, []);

  const count = banners.length;
  const step = width + GAP;
  // The banner on screen (the list can get shorter after a refresh).
  const current = Math.min(shown, Math.max(count - 1, 0));

  // Starts again after every move, so a swipe gives the banner its full 4 seconds.
  useEffect(() => {
    if (count < 2 || dragging || !focused || reduceMotion) return;
    const timer = setTimeout(() => {
      const next = (current + 1) % count;
      listRef.current?.scrollToOffset({ offset: next * step, animated: true });
      setShown(next);
    }, AUTO_NEXT_MS);
    return () => clearTimeout(timer);
  }, [current, count, step, dragging, focused, reduceMotion]);

  if (count === 0) {
    return null;
  }

  return (
    <View style={styles.box}>
      {/* Left-to-right and mirrored ("inverted") for Arabic, like Home's other sideways rows. */}
      <Animated.FlatList
        ref={listRef}
        horizontal
        inverted={isRTL}
        data={banners}
        keyExtractor={(item) => item.id}
        showsHorizontalScrollIndicator={false}
        style={styles.list}
        contentContainerStyle={styles.listContent}
        snapToInterval={step}
        decelerationRate="fast"
        disableIntervalMomentum
        onScroll={Animated.event([{ nativeEvent: { contentOffset: { x: scrollX } } }], {
          useNativeDriver: false,
        })}
        scrollEventThrottle={16}
        onScrollBeginDrag={() => setDragging(true)}
        onScrollEndDrag={() => setDragging(false)}
        onMomentumScrollEnd={(event) => {
          const index = Math.round(event.nativeEvent.contentOffset.x / step);
          setShown(Math.max(0, Math.min(banners.length - 1, index)));
        }}
        ItemSeparatorComponent={() => <View style={{ width: GAP }} />}
        renderItem={({ item }) => (
          <Pressable
            disabled={!item.url}
            onPress={() => item.url && router.push(item.url as Href)}
            accessibilityRole={item.url ? 'button' : 'image'}
            accessibilityLabel={item.title[language]}
            style={({ pressed }) => [
              styles.banner,
              { width, height: width / ASPECT, backgroundColor: colors.surface },
              pressed && styles.pressed,
            ]}>
            {/* Rounded and cut to shape inside, so the shadow outside isn't cut off. */}
            <View style={styles.inside}>
              <Image source={item.photo} style={styles.photo} contentFit="cover" transition={200} />
              {/* Shows that a tap opens something, like a button on the picture. */}
              {item.url && (
                <View
                  style={[styles.pill, isRTL ? styles.pillLeft : styles.pillRight, isRTL && styles.pillRTL]}>
                  <Text style={styles.pillText}>{t('bannerOpen')}</Text>
                  <Ionicons name={isRTL ? 'arrow-back' : 'arrow-forward'} size={15} color={PILL_TEXT} />
                </View>
              )}
            </View>
          </Pressable>
        )}
      />
      {banners.length > 1 && (
        <View
          style={[styles.dots, { flexDirection: isRTL ? 'row-reverse' : 'row' }]}
          accessibilityLabel={`${current + 1} / ${count}`}>
          {banners.map((banner, index) => {
            // Grows and takes the main color as its banner slides in, and shrinks as it leaves.
            const range = [(index - 1) * step, index * step, (index + 1) * step];
            return (
              <Animated.View
                key={banner.id}
                style={[
                  styles.dot,
                  {
                    width: scrollX.interpolate({
                      inputRange: range,
                      outputRange: [DOT, DOT_SHOWN, DOT],
                      extrapolate: 'clamp',
                    }),
                    backgroundColor: scrollX.interpolate({
                      inputRange: range,
                      outputRange: [colors.border, colors.tint, colors.border],
                      extrapolate: 'clamp',
                    }),
                  },
                ]}
              />
            );
          })}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    marginTop: 4,
    marginBottom: 16,
  },
  // Wider and taller than it looks: the room for the shadow overlaps what's around it, so
  // the space between the banners and the rest of Home stays the same.
  list: {
    marginHorizontal: -SIDE,
    marginVertical: -SHADOW_ROOM,
  },
  listContent: {
    paddingHorizontal: SIDE,
    paddingVertical: SHADOW_ROOM,
  },
  banner: {
    borderRadius: 14,
    boxShadow: SOFT_SHADOW,
  },
  inside: {
    flex: 1,
    borderRadius: 14,
    overflow: 'hidden',
  },
  // Pressed: shrinks a little, like a button.
  pressed: {
    opacity: 0.9,
    transform: [{ scale: 0.98 }],
  },
  pill: {
    position: 'absolute',
    bottom: 12,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    paddingVertical: 7,
    paddingHorizontal: 14,
    borderRadius: 999,
    backgroundColor: '#FFFFFF',
    shadowColor: '#000000',
    shadowOpacity: 0.18,
    shadowRadius: 6,
    shadowOffset: { width: 0, height: 2 },
    elevation: 3,
  },
  pillRight: {
    right: 12,
  },
  pillLeft: {
    left: 12,
  },
  pillRTL: {
    flexDirection: 'row-reverse',
  },
  pillText: {
    color: PILL_TEXT,
    fontSize: 13,
    fontWeight: '700',
  },
  photo: {
    width: '100%',
    height: '100%',
  },
  dots: {
    justifyContent: 'center',
    gap: 6,
    marginTop: 10,
  },
  dot: {
    height: DOT,
    borderRadius: DOT / 2,
  },
});
