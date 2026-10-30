import Ionicons from '@expo/vector-icons/Ionicons';
import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, FlatList, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import FilterSheet from '@/components/filter-sheet';
import ProductCard from '@/components/product-card';
import { fetchProducts } from '@/data/products-api';
import { EMPTY_FILTERS, type ProductCardItem, type ProductFilters } from '@/data/types';
import { useSettings } from '@/settings/settings-context';

const GUTTER = 16;
const GAP = 12;

export default function HomeScreen() {
  const { colors, t } = useSettings();
  const { width } = useWindowDimensions();
  const cardWidth = (width - GUTTER * 2 - GAP) / 2;

  const [filters, setFilters] = useState<ProductFilters>(EMPTY_FILTERS);
  const [seed, setSeed] = useState(() => Date.now());
  const [items, setItems] = useState<ProductCardItem[]>([]);
  const [nextPage, setNextPage] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  // Each load gets a number; an answer that arrives after a newer load started is ignored.
  const requestId = useRef(0);

  // Load the first page again when the filters change or the list is pulled to refresh.
  useEffect(() => {
    const id = ++requestId.current;
    setLoading(true);
    fetchProducts(0, filters, seed)
      .then((page) => {
        if (id !== requestId.current) return;
        setItems(page.items);
        setNextPage(page.nextPage);
      })
      .finally(() => {
        if (id !== requestId.current) return;
        setLoading(false);
        setRefreshing(false);
      });
  }, [filters, seed]);

  function loadMore() {
    if (loading || nextPage === null) return;
    const id = ++requestId.current;
    setLoading(true);
    fetchProducts(nextPage, filters, seed)
      .then((page) => {
        if (id !== requestId.current) return;
        setItems((current) => [...current, ...page.items]);
        setNextPage(page.nextPage);
      })
      .finally(() => {
        if (id === requestId.current) setLoading(false);
      });
  }

  function refresh() {
    setRefreshing(true);
    setSeed(Date.now());
  }

  const activeFilters =
    filters.sizes.length +
    filters.storeIds.length +
    (filters.minPrice === null ? 0 : 1) +
    (filters.maxPrice === null ? 0 : 1);
  const filterColor = activeFilters > 0 ? '#FFFFFF' : colors.text;

  return (
    <View style={[styles.screen, { backgroundColor: colors.background }]}>
      <View style={styles.toolbar}>
        <Pressable
          onPress={() => setShowFilters(true)}
          style={[styles.filterButton, { backgroundColor: activeFilters > 0 ? colors.tint : colors.card }]}>
          <Ionicons name="options-outline" size={18} color={filterColor} />
          <Text style={[styles.filterText, { color: filterColor }]}>
            {activeFilters > 0 ? `${t('filters')} (${activeFilters})` : t('filters')}
          </Text>
        </Pressable>
      </View>

      <FlatList
        data={items}
        keyExtractor={(item) => item.id}
        numColumns={2}
        columnWrapperStyle={styles.row}
        contentContainerStyle={styles.list}
        renderItem={({ item }) => <ProductCard product={item} width={cardWidth} />}
        onEndReached={loadMore}
        onEndReachedThreshold={0.5}
        refreshing={refreshing}
        onRefresh={refresh}
        ListEmptyComponent={
          loading ? undefined : <Text style={[styles.empty, { color: colors.muted }]}>{t('noProducts')}</Text>
        }
        ListFooterComponent={
          loading && !refreshing ? <ActivityIndicator style={styles.spinner} color={colors.muted} /> : undefined
        }
      />

      {showFilters && (
        <FilterSheet
          filters={filters}
          onApply={(next) => {
            setFilters(next);
            setShowFilters(false);
          }}
          onClose={() => setShowFilters(false)}
        />
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
  },
  toolbar: {
    flexDirection: 'row',
    justifyContent: 'flex-end',
    paddingHorizontal: GUTTER,
    paddingTop: 12,
    paddingBottom: 4,
  },
  filterButton: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    borderRadius: 18,
    paddingHorizontal: 14,
    paddingVertical: 8,
  },
  filterText: {
    fontSize: 15,
    fontWeight: '500',
  },
  list: {
    gap: GAP,
    paddingHorizontal: GUTTER,
    paddingTop: 8,
    paddingBottom: 24,
  },
  row: {
    gap: GAP,
  },
  empty: {
    textAlign: 'center',
    marginTop: 48,
    fontSize: 15,
  },
  spinner: {
    marginVertical: 16,
  },
});