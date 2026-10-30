import { useEffect, useState } from 'react';
import { FlatList, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import ChoiceRow from '@/components/choice-row';
import EmptyState from '@/components/empty-state';
import { useTabBarSpace } from '@/components/floating-tab-bar';
import ProductCard from '@/components/product-card';
import StoreRow from '@/components/store-row';
import { fetchProductsByIds, fetchStoresByIds } from '@/data/products-api';
import type { ProductCardItem, Store } from '@/data/types';
import { useFavorites } from '@/favorites/favorites-context';
import { useSettings } from '@/settings/settings-context';

const GUTTER = 16;
const GAP = 14;

type Kind = 'products' | 'stores';

export default function FavoritesScreen() {
  const { colors, isRTL, t } = useSettings();
  const { productIds, storeIds } = useFavorites();
  const insets = useSafeAreaInsets();
  const tabBarSpace = useTabBarSpace();
  const { width } = useWindowDimensions();
  const cardWidth = (width - GUTTER * 2 - GAP) / 2;

  const [kind, setKind] = useState<Kind>('products');
  const [products, setProducts] = useState<ProductCardItem[]>([]);
  const [stores, setStores] = useState<Store[]>([]);

  // Reload whenever something is saved or removed, anywhere in the app.
  useEffect(() => {
    let current = true;
    fetchProductsByIds(productIds)
      .then((found) => {
        if (current) setProducts(found);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [productIds]);

  useEffect(() => {
    let current = true;
    fetchStoresByIds(storeIds)
      .then((found) => {
        if (current) setStores(found);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [storeIds]);

  const header = (
    <View style={styles.header}>
      <Text style={[styles.title, { color: colors.text, textAlign: 'left' }]}>
        {t('tabFavorites')}
      </Text>
      <ChoiceRow
        options={[
          { value: 'products', label: `${t('favProducts')} (${productIds.length})` },
          { value: 'stores', label: `${t('favStores')} (${storeIds.length})` },
        ]}
        selected={kind}
        onSelect={setKind}
      />
    </View>
  );

  return (
    <View style={[styles.screen, { backgroundColor: colors.background, paddingTop: insets.top }]}>
      {kind === 'products' ? (
        <FlatList
          key="products"
          data={products}
          keyExtractor={(item) => item.id}
          numColumns={2}
          columnWrapperStyle={styles.gridRow}
          contentContainerStyle={[styles.grid, { paddingBottom: tabBarSpace }]}
          renderItem={({ item }) => <ProductCard product={item} width={cardWidth} />}
          ListHeaderComponent={header}
          ListEmptyComponent={
            <EmptyState icon="heart-outline" title={t('noSavedProducts')} hint={t('noSavedProductsHint')} />
          }
        />
      ) : (
        <FlatList
          key="stores"
          data={stores}
          keyExtractor={(store) => store.id}
          contentContainerStyle={[styles.list, { paddingBottom: tabBarSpace }]}
          renderItem={({ item }) => <StoreRow store={item} />}
          ListHeaderComponent={header}
          ListEmptyComponent={
            <EmptyState icon="storefront-outline" title={t('noSavedStores')} hint={t('noSavedStoresHint')} />
          }
        />
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
  },
  header: {
    gap: 14,
    paddingTop: 12,
    paddingBottom: 6,
  },
  title: {
    fontSize: 32,
    fontWeight: '800',
  },
  grid: {
    gap: 20,
    paddingHorizontal: GUTTER,
  },
  gridRow: {
    gap: GAP,
  },
  list: {
    gap: 12,
    paddingHorizontal: GUTTER,
  },
});