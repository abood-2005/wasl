import { useEffect, useState } from 'react';
import { FlatList, StyleSheet, useWindowDimensions } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import EmptyState from '@/components/empty-state';
import ProductCard from '@/components/product-card';
import { fetchProductsByIds } from '@/data/products-api';
import type { ProductCardItem } from '@/data/types';
import { useRecentlyViewed } from '@/history/recently-viewed-context';
import { useSettings } from '@/settings/settings-context';
import { useGlassTop } from '@/utils/glass-header';

const GUTTER = 16;
const GAP = 14;

// All the products opened lately (the arrow on Home's "Recently viewed" box), newest first.
export default function RecentlyViewedScreen() {
  const { colors, t } = useSettings();
  const { viewedIds } = useRecentlyViewed();
  const insets = useSafeAreaInsets();
  const top = useGlassTop();
  const { width } = useWindowDimensions();
  const cardWidth = (width - GUTTER * 2 - GAP) / 2;
  const [products, setProducts] = useState<ProductCardItem[]>([]);

  useEffect(() => {
    let current = true;
    fetchProductsByIds(viewedIds)
      .then((found) => {
        if (current) setProducts(found);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [viewedIds]);

  return (
    <FlatList
      data={products}
      keyExtractor={(item) => item.id}
      numColumns={2}
      style={{ backgroundColor: colors.background }}
      columnWrapperStyle={styles.row}
      contentContainerStyle={[styles.grid, { paddingTop: GUTTER + top, paddingBottom: insets.bottom + 24 }]}
      scrollIndicatorInsets={{ top }}
      renderItem={({ item }) => <ProductCard product={item} width={cardWidth} />}
      ListEmptyComponent={<EmptyState icon="time-outline" title={t('noRecentlyViewed')} hint={t('noRecentlyViewedHint')} />}
    />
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