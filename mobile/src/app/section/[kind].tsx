import { Stack, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { FlatList, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuth } from '@/auth/auth-context';
import EmptyState from '@/components/empty-state';
import ErrorState from '@/components/error-state';
import { timeLeft } from '@/components/flash-countdown';
import FlashSaleHeader from '@/components/flash-sale-header';
import { FLASH_BLACK, FLASH_YELLOW } from '@/components/home-banners';
import { SALE_COLOR } from '@/components/price-tag';
import ProductCard from '@/components/product-card';
import { SkeletonGrid } from '@/components/skeleton';
import {
  fetchFlashSale,
  fetchFromSavedStores,
  fetchNewArrivals,
  fetchNewThisWeek,
  fetchOnSale,
  fetchTrending,
} from '@/data/products-api';
import type { ProductCardItem } from '@/data/types';
import { useFavorites } from '@/favorites/favorites-context';
import type { StringKey } from '@/i18n/strings';
import { useSettings } from '@/settings/settings-context';
import { useGlassTop } from '@/utils/glass-header';

const GUTTER = 16;
const GAP = 14;
// How many products the full list shows (the most the API sends for one row).
const FULL_LIST = 20;
// Flash sale cards say "Only 3 left" from this many pieces down.
const LOW_LEFT = 10;

// The sections on Home that have a full list (the round arrow on each section's box), and
// "New this week", opened from the Thursday notification.
export type SectionKind = 'trending' | 'saved-stores' | 'new-arrivals' | 'sale' | 'flash-sale' | 'new-this-week';

const TITLES: Record<SectionKind, StringKey> = {
  trending: 'trendingTitle',
  'saved-stores': 'savedStoresTitle',
  'new-arrivals': 'newArrivalsTitle',
  sale: 'saleTitle',
  'flash-sale': 'flashSaleTitle',
  'new-this-week': 'newThisWeekTitle',
};

// One page for every Home section: the same products as the sideways row, but all of them in a grid.
export default function SectionScreen() {
  const { kind } = useLocalSearchParams<{ kind: SectionKind }>();
  const { colors, t } = useSettings();
  const { storeIds } = useFavorites();
  const { customer } = useAuth();
  const signInToken = customer?.token;
  const insets = useSafeAreaInsets();
  const top = useGlassTop();
  const { width } = useWindowDimensions();
  const cardWidth = (width - GUTTER * 2 - GAP) / 2;
  const [products, setProducts] = useState<ProductCardItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  // Raised by Try again, to load once more.
  const [attempt, setAttempt] = useState(0);
  // New arrivals and Sale come in random order; the order is picked once when the page opens.
  const [seed] = useState(() => Date.now());
  // Flash sale: one clock for the header and every card's countdown.
  const flash = kind === 'flash-sale';
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!flash) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [flash]);

  useEffect(() => {
    let current = true;
    setLoading(true);
    setFailed(false);
    const load =
      kind === 'trending'
        ? fetchTrending(FULL_LIST)
        : kind === 'new-arrivals'
          ? fetchNewArrivals(seed, FULL_LIST)
          : kind === 'sale'
            ? fetchOnSale(seed, FULL_LIST)
            : kind === 'flash-sale'
              ? fetchFlashSale(FULL_LIST)
              : kind === 'new-this-week'
                ? fetchNewThisWeek(storeIds, signInToken)
                : fetchFromSavedStores(storeIds, FULL_LIST);
    load
      .then((found) => {
        if (!current) return;
        setProducts(found);
        setLoading(false);
      })
      .catch(() => {
        if (!current) return;
        setFailed(true);
        setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [kind, seed, storeIds, signInToken, attempt]);

  const title = TITLES[kind] ? t(TITLES[kind]) : '';

  return (
    <>
      <Stack.Screen options={{ title }} />
      <FlatList
        data={products}
        keyExtractor={(item) => item.id}
        numColumns={2}
        style={{ backgroundColor: colors.background }}
        columnWrapperStyle={styles.row}
        contentContainerStyle={[styles.grid, { paddingTop: GUTTER + top, paddingBottom: insets.bottom + 24 }]}
        scrollIndicatorInsets={{ top }}
        ListHeaderComponent={flash && products.length > 0 ? <FlashSaleHeader products={products} now={now} /> : undefined}
        renderItem={({ item }) => {
          if (!flash || !item.flashSale) return <ProductCard product={item} width={cardWidth} />;
          // Under each flash sale card: its own countdown, and how few are left at this price.
          const ends = timeLeft(item.flashSale.endsAt, now, t('flashDayForms'));
          const left = item.flashSale.left;
          return (
            <View style={{ width: cardWidth }}>
              <ProductCard product={item} width={cardWidth} />
              <View style={styles.flashLine}>
                {ends && (
                  <View style={styles.flashChip}>
                    <Text style={styles.flashChipText}>{ends}</Text>
                  </View>
                )}
                {left !== null && left <= LOW_LEFT && (
                  <Text numberOfLines={1} style={styles.flashLeft}>
                    {t('flashLeftShort').replace('{n}', String(left))}
                  </Text>
                )}
              </View>
            </View>
          );
        }}
        ListEmptyComponent={
          loading ? (
            <SkeletonGrid cardWidth={cardWidth} />
          ) : failed ? (
            <ErrorState onRetry={() => setAttempt((n) => n + 1)} />
          ) : (
            <EmptyState icon="pricetags-outline" title={t('noProductsHere')} hint={t('noProductsHereHint')} />
          )
        }
      />
    </>
  );
}

const styles = StyleSheet.create({
  grid: {
    gap: 20,
    padding: GUTTER,
  },
  row: {
    gap: GAP,
  },
  flashLine: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: 8,
    marginTop: 8,
    paddingHorizontal: 4,
  },
  flashChip: {
    paddingVertical: 4,
    paddingHorizontal: 8,
    borderRadius: 8,
    backgroundColor: FLASH_BLACK,
  },
  flashChipText: {
    color: FLASH_YELLOW,
    fontSize: 13,
    fontWeight: '800',
    fontVariant: ['tabular-nums'],
  },
  flashLeft: {
    color: SALE_COLOR,
    fontSize: 13,
    fontWeight: '700',
  },
});