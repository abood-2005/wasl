import Ionicons from '@expo/vector-icons/Ionicons';
import { Stack, useLocalSearchParams } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { FlatList, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import EmptyState from '@/components/empty-state';
import ErrorState, { LoadMoreError } from '@/components/error-state';
import FilterSheet from '@/components/filter-sheet';
import MarkLoader from '@/components/mark-loader';
import ProductCard from '@/components/product-card';
import { SkeletonGrid } from '@/components/skeleton';
import { ApiError } from '@/data/api-client';
import { type EventInfo, fetchEvent, fetchProducts } from '@/data/products-api';
import { EMPTY_FILTERS, type ProductCardItem, type ProductFilters } from '@/data/types';
import { useSettings } from '@/settings/settings-context';
import { useGlassTop } from '@/utils/glass-header';

const GUTTER = 16;
const GAP = 14;

function countFilters(filters: ProductFilters) {
  return (
    (filters.sort === 'random' ? 0 : 1) +
    filters.sizes.length +
    filters.categoryIds.length +
    (filters.gender === null ? 0 : 1) +
    (filters.minPrice === null ? 0 : 1) +
    (filters.maxPrice === null ? 0 : 1) +
    (filters.onSale ? 1 : 0)
  );
}

// An event's page, such as Christmas (a Home banner opens it): the products Mooda approved
// for it, in a grid that loads more as it scrolls, with the same filters as Home.
export default function EventScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { colors, language, t } = useSettings();
  const insets = useSafeAreaInsets();
  const top = useGlassTop();
  const { width } = useWindowDimensions();
  const cardWidth = (width - GUTTER * 2 - GAP) / 2;
  const [event, setEvent] = useState<EventInfo | null>(null);
  const [ended, setEnded] = useState(false);
  const [filters, setFilters] = useState<ProductFilters>(EMPTY_FILTERS);
  const [showFilters, setShowFilters] = useState(false);
  const [products, setProducts] = useState<ProductCardItem[]>([]);
  const [nextPage, setNextPage] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [moreFailed, setMoreFailed] = useState(false);
  // Raised by Try again, to load once more.
  const [attempt, setAttempt] = useState(0);
  // The order is picked once when the page opens, and kept from page to page.
  const [seed] = useState(() => Date.now());
  // Each load gets a number; an answer that arrives after a newer load started is ignored.
  const requestId = useRef(0);

  useEffect(() => {
    let current = true;
    fetchEvent(id)
      .then((found) => {
        if (current) setEvent(found);
      })
      .catch((error) => {
        if (current && error instanceof ApiError && error.status === 404) setEnded(true);
      });
    return () => {
      current = false;
    };
  }, [id, attempt]);

  useEffect(() => {
    const request = ++requestId.current;
    setLoading(true);
    setFailed(false);
    setMoreFailed(false);
    fetchProducts(0, filters, seed, undefined, id)
      .then((page) => {
        if (request !== requestId.current) return;
        setProducts(page.items);
        setNextPage(page.nextPage);
      })
      .catch(() => {
        if (request === requestId.current) setFailed(true);
      })
      .finally(() => {
        if (request === requestId.current) setLoading(false);
      });
  }, [id, filters, seed, attempt]);

  function loadMore() {
    if (loading || nextPage === null) return;
    const request = ++requestId.current;
    setLoading(true);
    setMoreFailed(false);
    fetchProducts(nextPage, filters, seed, undefined, id)
      .then((page) => {
        if (request !== requestId.current) return;
        setProducts((shown) => [...shown, ...page.items.filter((item) => !shown.some((s) => s.id === item.id))]);
        setNextPage(page.nextPage);
      })
      .catch(() => {
        if (request === requestId.current) setMoreFailed(true);
      })
      .finally(() => {
        if (request === requestId.current) setLoading(false);
      });
  }

  const activeFilters = countFilters(filters);
  const filterColor = activeFilters > 0 ? '#FFFFFF' : colors.text;
  const title = event ? event.name[language] : '';

  if (ended) {
    return (
      <>
        <Stack.Screen options={{ title: '' }} />
        <View style={[styles.ended, { backgroundColor: colors.background, paddingTop: top }]}>
          <EmptyState icon="calendar-outline" title={t('eventEnded')} hint={t('eventEndedHint')} />
        </View>
      </>
    );
  }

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
        onEndReached={loadMore}
        onEndReachedThreshold={0.6}
        renderItem={({ item }) => <ProductCard product={item} width={cardWidth} eventId={id} />}
        ListHeaderComponent={
          <View style={styles.header}>
            <Text style={[styles.until, { color: colors.muted, textAlign: 'left' }]}>
              {event ? t('eventUntil').replace('{date}', event.endsOn) : ''}
            </Text>
            <Pressable
              onPress={() => setShowFilters(true)}
              accessibilityRole="button"
              style={[
                styles.filterButton,
                { backgroundColor: activeFilters > 0 ? colors.tint : colors.card, borderColor: colors.border },
              ]}>
              <Ionicons name="options-outline" size={18} color={filterColor} />
              <Text style={[styles.filterText, { color: filterColor }]}>
                {activeFilters > 0 ? `${t('filters')} (${activeFilters})` : t('filters')}
              </Text>
            </Pressable>
          </View>
        }
        ListEmptyComponent={
          loading ? (
            <SkeletonGrid cardWidth={cardWidth} />
          ) : failed ? (
            <ErrorState onRetry={() => setAttempt((n) => n + 1)} />
          ) : (
            <EmptyState icon="pricetags-outline" title={t('noProductsHere')} hint={t('noProductsHereHint')} />
          )
        }
        ListFooterComponent={
          products.length > 0 && loading ? (
            <MarkLoader style={styles.spinner} />
          ) : moreFailed ? (
            <LoadMoreError onRetry={loadMore} />
          ) : undefined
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
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
  },
  until: {
    flex: 1,
    fontSize: 15,
  },
  filterButton: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    borderRadius: 22,
    borderWidth: StyleSheet.hairlineWidth,
    paddingHorizontal: 16,
    paddingVertical: 10,
  },
  filterText: {
    fontSize: 15,
    fontWeight: '600',
  },
  spinner: {
    marginVertical: 16,
  },
  ended: {
    flex: 1,
    justifyContent: 'center',
  },
});
