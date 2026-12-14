import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router, useFocusEffect, type Href } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, Animated, FlatList, Pressable, StyleSheet, Text, View } from 'react-native';

import FlashCountdown from '@/components/flash-countdown';
import { SECTION, SOFT_SHADOW } from '@/constants/colors';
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
// The flash sale banner's lightning, warm on its green.
const FLASH_YELLOW = '#F4C95D';

// The flash sale's own banner shows up to this many of its products.
const FLASH_PHOTOS = 3;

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
function biggestPercent(products: ProductCardItem[]): number {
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
            const photos = flashSale.filter((product) => product.photo).slice(0, FLASH_PHOTOS);
            return (
              <Pressable
                onPress={() => router.push({ pathname: '/section/[kind]', params: { kind: 'flash-sale' } })}
                accessibilityRole="button"
                accessibilityLabel={t('flashSaleTitle')}
                style={({ pressed }) => [
                  styles.banner,
                  { width, height: width / ASPECT, backgroundColor: SECTION },
                  pressed && styles.pressed,
                ]}>
                <View style={[styles.inside, styles.flash, { direction: isRTL ? 'rtl' : 'ltr' }]}>
                  <View style={styles.flashText}>
                    <View style={styles.flashTitleRow}>
                      <Ionicons name="flash" size={22} color={FLASH_YELLOW} />
                      <Text numberOfLines={1} style={styles.flashTitle}>
                        {t('flashSaleTitle')}
                      </Text>
                    </View>
                    {percent > 0 && (
                      <Text numberOfLines={1} style={styles.flashPercent}>
                        {t('flashUpTo').replace('{percent}', String(percent))}
                      </Text>
                    )}
                    {endsAt && <FlashCountdown endsAt={endsAt} style={styles.flashCountdown} />}
                  </View>
                  <View style={styles.flashPhotos}>
                    {photos.map((product, index) => (
                      <Image
                        key={product.id}
                        source={product.photo}
                        style={[
                          styles.flashPhoto,
                          { width: width * 0.2, height: width * 0.27 },
                          index > 0 && styles.flashPhotoNext,
                        ]}
                        contentFit="cover"
                        transition={200}
                      />
                    ))}
                  </View>
                </View>
                {pill}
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
  // The flash sale's banner: its words at the start, its products' photos at the end.
  flash: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    paddingHorizontal: 18,
  },
  flashText: {
    flex: 1,
    gap: 6,
    // Clear of the "Shop now" pill at the bottom.
    paddingBottom: 26,
  },
  flashTitleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
  },
  flashTitle: {
    flexShrink: 1,
    color: '#FFFFFF',
    fontSize: 24,
    fontWeight: '800',
    textAlign: 'left',
  },
  flashPercent: {
    color: FLASH_YELLOW,
    fontSize: 17,
    fontWeight: '800',
    textAlign: 'left',
  },
  flashCountdown: {
    color: '#FFFFFF',
    fontSize: 14,
    fontWeight: '700',
    textAlign: 'left',
  },
  flashPhotos: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingBottom: 26,
  },
  flashPhoto: {
    borderRadius: 10,
    borderWidth: 2,
    borderColor: '#FFFFFF',
  },
  // Each next photo overlaps the one before, like a fanned stack.
  flashPhotoNext: {
    marginStart: -18,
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
