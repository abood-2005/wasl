import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router, useFocusEffect, type Href } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, Animated, Easing, FlatList, Pressable, StyleSheet, Text, View } from 'react-native';

import { timeLeft } from '@/components/flash-countdown';
import { SOFT_SHADOW } from '@/constants/colors';
import type { Banner } from '@/data/products-api';
import type { ProductCardItem } from '@/data/types';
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
// The flash sale banner: streetwear yellow and black.
// Also the Flash sale page's (flash-sale-header.tsx).
export const FLASH_YELLOW = '#FFD60A';
export const FLASH_BLACK = '#111111';
// The black strip along its top, and how fast its words move (points a second).
const STRIP_HEIGHT = 24;
const STRIP_SPEED = 30;
const STRIP_COPIES = 8;

// "FLASH SALE · FLASH SALE · ..." moving along the top, or still for Reduce Motion.
export function FlashStrip({ moving }: { moving: boolean }) {
  const { language, t } = useSettings();
  const [segment, setSegment] = useState(0);
  const [offset] = useState(() => new Animated.Value(0));
  useEffect(() => {
    if (!moving || segment <= 0) return;
    offset.setValue(0);
    // One copy's width, again and again: the next copy takes its place, so it never jumps.
    const loop = Animated.loop(
      Animated.timing(offset, {
        toValue: -segment,
        duration: (segment / STRIP_SPEED) * 1000,
        easing: Easing.linear,
        useNativeDriver: true,
      }),
    );
    loop.start();
    return () => loop.stop();
  }, [moving, segment, offset]);
  const word = `${t('flashStrip')}  ·  `;
  return (
    <View style={styles.strip} accessible={false} importantForAccessibility="no-hide-descendants">
      <Animated.View style={[styles.stripRow, { transform: [{ translateX: offset }] }]}>
        {Array.from({ length: STRIP_COPIES }, (_, index) => (
          <Text
            key={index}
            numberOfLines={1}
            style={[styles.stripText, language === 'ar' && styles.joined]}
            onLayout={index === 0 ? (event) => setSegment(event.nativeEvent.layout.width) : undefined}>
            {word}
          </Text>
        ))}
      </Animated.View>
    </View>
  );
}

// "Ends in 20:40:21", the time in bold, each second; nothing once the time is up.
function FlashEnds({ endsAt }: { endsAt: string }) {
  const { t } = useSettings();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const left = timeLeft(endsAt, now);
  if (!left) return null;
  const [before, after = ''] = t('flashEndsIn').split('{time}');
  return (
    <Text numberOfLines={1} style={styles.flashEnds}>
      {before}
      {/* The digits always left to right, also in Arabic. */}
      <Text style={styles.flashEndsTime}>{`\u2066${left}\u2069`}</Text>
      {after}
    </Text>
  );
}

type Props = {
  banners: Banner[];
  // The products in a flash sale now, soonest to end first: a banner of its own, first, that
  // opens the Flash sale page. Empty: no flash sale banner.
  flashSale?: ProductCardItem[];
  // How wide one banner is: the screen minus Home's side spaces.
  width: number;
};

// One picture in the row: a banner from the admin site, or the flash sale's.
type Slide = { kind: 'banner'; id: string; banner: Banner } | { kind: 'flash'; id: string };

// The biggest saving in the flash sale, in whole percent (0 when none is known).
export function biggestPercent(products: ProductCardItem[]): number {
  let best = 0;
  for (const product of products) {
    if (product.wasPrice && product.wasPrice > product.price) {
      best = Math.max(best, Math.round((1 - product.price / product.wasPrice) * 100));
    }
  }
  return best;
}

// The pictures at the top of Home: a flash sale while there is one, then the admin site's
// banners, such as "Eid collection". They move on by themselves every 4 seconds; swipe
// sideways to move yourself. A tap opens the Flash sale page, a store's page, a Home section
// or an event.
export default function HomeBanners({ banners, flashSale = [], width }: Props) {
  const { colors, isRTL, language, t } = useSettings();
  const [shown, setShown] = useState(0);
  const listRef = useRef<FlatList<Slide>>(null);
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

  const slides: Slide[] = [
    ...(flashSale.length ? [{ kind: 'flash' as const, id: 'flash-sale' }] : []),
    ...banners.map((banner) => ({ kind: 'banner' as const, id: banner.id, banner })),
  ];
  const count = slides.length;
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
        data={slides}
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
          setShown(Math.max(0, Math.min(count - 1, index)));
        }}
        ItemSeparatorComponent={() => <View style={{ width: GAP }} />}
        renderItem={({ item: slide }) => {
          // Shows that a tap opens something, like a button on the picture.
          const pill = (
            <View style={[styles.pill, isRTL ? styles.pillLeft : styles.pillRight, isRTL && styles.pillRTL]}>
              <Text style={styles.pillText}>{t('bannerOpen')}</Text>
              <Ionicons name={isRTL ? 'arrow-back' : 'arrow-forward'} size={15} color={PILL_TEXT} />
            </View>
          );
          if (slide.kind === 'flash') {
            const percent = biggestPercent(flashSale);
            const endsAt = flashSale[0]?.flashSale?.endsAt;
            const photo = flashSale.find((product) => product.photo)?.photo ?? null;
            const tile = Math.round(width * 0.24);
            const saving = t('flashUpTo').replace('{percent}', String(percent));
            return (
              <Pressable
                onPress={() => router.push({ pathname: '/section/[kind]', params: { kind: 'flash-sale' } })}
                accessibilityRole="button"
                accessibilityLabel={percent > 0 ? `${t('flashSaleTitle')}, ${saving}` : t('flashSaleTitle')}
                style={({ pressed }) => [
                  styles.banner,
                  styles.flashBanner,
                  { width, height: width / ASPECT },
                  pressed && styles.pressed,
                ]}>
                <View style={[styles.inside, styles.flashInside]}>
                  <FlashStrip moving={!reduceMotion && focused} />
                  <View style={[styles.flashBody, { direction: isRTL ? 'rtl' : 'ltr' }]}>
                    <View style={styles.flashWords}>
                      {percent > 0 ? (
                        <>
                          <Text numberOfLines={1} style={styles.flashUpTo}>
                            {t('flashUpToLine')}
                          </Text>
                          <Text numberOfLines={1} adjustsFontSizeToFit style={styles.flashBig}>
                            {t('flashPercentOff').replace('{percent}', String(percent))}
                          </Text>
                        </>
                      ) : (
                        <Text numberOfLines={1} adjustsFontSizeToFit style={styles.flashBig}>
                          {t('flashSaleTitle')}
                        </Text>
                      )}
                      {endsAt && <FlashEnds endsAt={endsAt} />}
                    </View>
                    {photo && (
                      <View style={[styles.flashTile, { width: tile, height: tile }]}>
                        <Image source={photo} style={styles.flashPhoto} contentFit="cover" transition={200} />
                      </View>
                    )}
                  </View>
                  <View style={[styles.flashButton, isRTL && styles.pillRTL]}>
                    <Text style={styles.flashButtonText}>{t('bannerOpen')}</Text>
                    <Ionicons name={isRTL ? 'arrow-back' : 'arrow-forward'} size={16} color="#FFFFFF" />
                  </View>
                </View>
              </Pressable>
            );
          }
          const item = slide.banner;
          return (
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
                {item.url && pill}
              </View>
            </Pressable>
          );
        }}
      />
      {count > 1 && (
        <View
          style={[styles.dots, { flexDirection: isRTL ? 'row-reverse' : 'row' }]}
          accessibilityLabel={`${current + 1} / ${count}`}>
          {slides.map((slide, index) => {
            // Grows and takes the main color as its banner slides in, and shrinks as it leaves.
            const range = [(index - 1) * step, index * step, (index + 1) * step];
            return (
              <Animated.View
                key={slide.id}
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
  // The flash sale's banner: a moving black strip on top, the saving and the countdown with a
  // tilted photo on yellow, and a wide black "Shop now" at the bottom. The app's own font.
  flashBanner: {
    backgroundColor: FLASH_YELLOW,
    borderRadius: 18,
  },
  flashInside: {
    borderRadius: 18,
  },
  strip: {
    height: STRIP_HEIGHT,
    justifyContent: 'center',
    overflow: 'hidden',
    backgroundColor: FLASH_BLACK,
  },
  stripRow: {
    flexDirection: 'row',
    direction: 'ltr',
  },
  stripText: {
    color: FLASH_YELLOW,
    fontSize: 13,
    fontWeight: '800',
    letterSpacing: 2,
  },
  // Arabic letters join up: space between them breaks the words apart.
  joined: {
    letterSpacing: 0,
  },
  flashBody: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    paddingHorizontal: 14,
  },
  flashWords: {
    flex: 1,
  },
  flashUpTo: {
    color: FLASH_BLACK,
    fontSize: 13,
    fontWeight: '500',
    textAlign: 'left',
  },
  flashBig: {
    color: FLASH_BLACK,
    fontSize: 34,
    fontWeight: '800',
    lineHeight: 40,
    textAlign: 'left',
  },
  flashEnds: {
    color: FLASH_BLACK,
    fontSize: 12,
    textAlign: 'left',
  },
  flashEndsTime: {
    fontWeight: '800',
  },
  // A white card, a little tilted, like a sticker.
  flashTile: {
    padding: 5,
    borderRadius: 12,
    backgroundColor: '#FFFFFF',
    transform: [{ rotate: '-6deg' }],
  },
  flashPhoto: {
    flex: 1,
    borderRadius: 8,
  },
  flashButton: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    height: 32,
    marginHorizontal: 12,
    marginBottom: 10,
    borderRadius: 10,
    backgroundColor: FLASH_BLACK,
  },
  flashButtonText: {
    color: '#FFFFFF',
    fontSize: 14,
    fontWeight: '700',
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
