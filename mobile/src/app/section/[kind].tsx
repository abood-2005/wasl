import { Stack, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { FlatList, StyleSheet, useWindowDimensions } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import EmptyState from '@/components/empty-state';
import ErrorState from '@/components/error-state';
import ProductCard from '@/components/product-card';
import { SkeletonGrid } from '@/components/skeleton';
import {
  fetchFlashSale,
  fetchFromSavedStores,
  fetchNewArrivals,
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

// The sections on Home that have a full list (the round arrow on each section's box).
export type SectionKind = 'trending' | 'saved-stores' | 'new-arrivals' | 'sale' | 'flash-sale';

const TITLES: Record<SectionKind, StringKey> = {
  trending: 'trendingTitle',
  'saved-stores': 'savedStoresTitle',
  'new-arrivals': 'newArrivalsTitle',
  sale: 'saleTitle',
  'flash-sale': 'flashSaleTitle',
};

// One page for every Home section: the same products as the sideways row, but all of them in a grid.
export default function SectionScreen() {
  const { kind } = useLocalSearchParams<{ kind: SectionKind }>();
  const { colors, t } = useSettings();
  const { storeIds } = useFavorites();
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
  }, [kind, seed, storeIds, attempt]);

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
        renderItem={({ item }) => <ProductCard product={item} width={cardWidth} />}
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
});