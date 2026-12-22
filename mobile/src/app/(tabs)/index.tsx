import Ionicons from '@expo/vector-icons/Ionicons';
import { router, useScrollToTop } from 'expo-router';
import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Animated,
  FlatList,
  Platform,
  Pressable,
  RefreshControl,
  StyleSheet,
  Text,
  useWindowDimensions,
  View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import FilterSheet from '@/components/filter-sheet';
import HomeBanners from '@/components/home-banners';
import { tourScroller, tourTarget } from '@/components/first-tour';
import EmptyState from '@/components/empty-state';
import ErrorState, { LoadMoreError } from '@/components/error-state';
import AssistantButton from '@/components/assistant-button';
import { useTabBarSpace } from '@/components/floating-tab-bar';
import MarkLoader from '@/components/mark-loader';
import ProductCard from '@/components/product-card';
import ProductRail from '@/components/product-rail';
import RecentlyViewed from '@/components/recently-viewed';
import { SkeletonGrid } from '@/components/skeleton';
import { readCache, writeCache } from '@/data/cache';
import {
  type Banner,
  fetchBanners,
  fetchFromSavedStores,
  fetchNewArrivals,
  fetchFlashSale,
  fetchOnSale,
  fetchProducts,
  type ForYouSignals,
  addNewItems,
  fetchProductsByIds,
  fetchTrending,
} from '@/data/products-api';
import { EMPTY_FILTERS, type ProductCardItem, type ProductFilters } from '@/data/types';
import { useAuth } from '@/auth/auth-context';
import { useFavorites } from '@/favorites/favorites-context';
import { useRecentlyViewed } from '@/history/recently-viewed-context';
import { useSettings } from '@/settings/settings-context';
import { markHomeReady } from '@/utils/opening-gate';
import type { SectionKind } from '../section/[kind]';
const GUTTER = 16;
const GAP = 14;

// The sideways rows sit between the grid's rows instead of one after another:
// "Trending" after the 3rd row of products, "Sale" after the 5th, "From stores you saved"
// after the 7th, "New arrivals" after the 20th. A flash sale is the first of the banners at
// the top (home-banners.tsx).
const TRENDING_AFTER_ROW = 3;
const SALE_AFTER_ROW = 5;
const SAVED_STORES_AFTER_ROW = 7;
const NEW_ARRIVALS_AFTER_ROW = 20;

// Home as the customer last saw it shows at once when the app opens, if not older than this;
// the fresh one then loads in the background.
const KEPT_FOR = 24 * 60 * 60 * 1000;
type KeptList = { seed: number; items: ProductCardItem[]; nextPage: number | null };
// `sale` is missing in what an older app version kept.
type KeptRails = { trending: ProductCardItem[]; newArrivals: ProductCardItem[]; sale?: ProductCardItem[] };

// Two answers with the same content: the one on screen is kept, so nothing is redrawn.
function same(a: unknown, b: unknown) {
  return JSON.stringify(a) === JSON.stringify(b);
}

type Row =
  | { kind: 'products'; key: string; items: ProductCardItem[] }
  | { kind: 'trending' | 'sale' | 'savedStores' | 'newArrivals'; key: string };

function buildRows(items: ProductCardItem[], withRails: boolean): Row[] {
  const rows: Row[] = [];
  let productRows = 0;
  for (let i = 0; i < items.length; i += 2) {
    const pair = items.slice(i, i + 2);
    rows.push({ kind: 'products', key: pair.map((p) => p.id).join('-'), items: pair });
    productRows += 1;
    if (withRails && productRows === TRENDING_AFTER_ROW) rows.push({ kind: 'trending', key: 'trending' });
    if (withRails && productRows === SALE_AFTER_ROW) rows.push({ kind: 'sale', key: 'sale' });
    if (withRails && productRows === SAVED_STORES_AFTER_ROW) rows.push({ kind: 'savedStores', key: 'savedStores' });
    if (withRails && productRows === NEW_ARRIVALS_AFTER_ROW) rows.push({ kind: 'newArrivals', key: 'newArrivals' });
  }
  return rows;
}

export default function HomeScreen() {
  const { colors, t } = useSettings();
  const insets = useSafeAreaInsets();
  const tabBarSpace = useTabBarSpace();
  const { width } = useWindowDimensions();
  const cardWidth = (width - GUTTER * 2 - GAP) / 2;
    const { viewedIds, loaded: viewedLoaded } = useRecentlyViewed();
  const { storeIds, productIds, loaded: favoritesLoaded } = useFavorites();
  const { customer } = useAuth();
  // "For you" waits until the phone's saved and viewed lists have been read.
  const signalsLoaded = viewedLoaded && favoritesLoaded;
  // What "For you" is based on right now; each list keeps the ones it started with (below),
  // so viewing or saving a product doesn't reshuffle the pages already loading.
  const latestSignals = useRef<ForYouSignals>({ savedProductIds: [], savedStoreIds: [], viewedProductIds: [] });
  const listSignals = useRef<ForYouSignals | undefined>(undefined);
  // Before the list effect below, so a new list starts from the newest signals.
  useEffect(() => {
    latestSignals.current = {
      savedProductIds: productIds,
      savedStoreIds: storeIds,
      viewedProductIds: viewedIds,
      token: customer?.token,
    };
  }, [productIds, storeIds, viewedIds, customer?.token]);

  const [filters, setFilters] = useState<ProductFilters>(EMPTY_FILTERS);
  const [seed, setSeed] = useState(() => Date.now());
  const [items, setItems] = useState<ProductCardItem[]>([]);
  const [recent, setRecent] = useState<ProductCardItem[]>([]);
  const [trending, setTrending] = useState<ProductCardItem[]>([]);
  const [fromSavedStores, setFromSavedStores] = useState<ProductCardItem[]>([]);
  const [newArrivals, setNewArrivals] = useState<ProductCardItem[]>([]);
  const [sale, setSale] = useState<ProductCardItem[]>([]);
  // Not kept on the phone: its prices and countdown are only right for a while.
  const [flashSale, setFlashSale] = useState<ProductCardItem[]>([]);
  const [banners, setBanners] = useState<Banner[]>([]);
  const [nextPage, setNextPage] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  // The first page failed to load (shows Try again), or the next page did (a small line under the list).
  const [failed, setFailed] = useState(false);
  const [moreFailed, setMoreFailed] = useState(false);
  // Raised by Try again, to load once more.
  const [attempt, setAttempt] = useState(0);
  // Each load gets a number; an answer that arrives after a newer load started is ignored.
  const requestId = useRef(0);
  // The list without filters is the one kept for next time.
  const isDefaultList = same(filters, EMPTY_FILTERS);

  // Home as it was last time shows at once (if not too old). The loads below then wait for this,
  // and ask for the same order (seed), so the products on screen don't reshuffle.
  const [keptRead, setKeptRead] = useState(false);
  // True while the list on screen came from the phone and the fresh one hasn't arrived yet.
  const showingKept = useRef(false);
  useEffect(() => {
    Promise.all([
      readCache<KeptList>('home.list', KEPT_FOR),
      readCache<KeptRails>('home.rails', KEPT_FOR),
      readCache<Banner[]>('home.banners', KEPT_FOR),
    ])
      .then(([list, rails, keptBanners]) => {
        if (list) {
          setSeed(list.seed);
          setItems(list.items);
          setNextPage(list.nextPage);
          setLoading(false);
          showingKept.current = true;
          markHomeReady();
        }
        if (rails) {
          setTrending(rails.trending);
          setNewArrivals(rails.newArrivals);
          setSale(rails.sale ?? []);
        }
        if (keptBanners) setBanners(keptBanners);
      })
      .finally(() => setKeptRead(true));
  }, []);
  // Tapping the Home icon while already on Home scrolls back to the top.
  const listRef = useRef<FlatList<Row>>(null);
  useScrollToTop(listRef);
  // How far the list is scrolled, for the first-open tour.
  const scrolled = useRef(0);
  // The first-open tour may scroll Home to show the first product card (components/first-tour.tsx).
  useEffect(() => {
    tourScroller({
      by: (distance) =>
        listRef.current?.scrollToOffset({ offset: Math.max(0, scrolled.current + distance), animated: true }),
      top: () => listRef.current?.scrollToOffset({ offset: 0, animated: true }),
    });
    return () => tourScroller(null);
  }, []);
  // How far the list is pulled down past its top; shows the M behind it (iPhone).
  const [pull] = useState(() => new Animated.Value(0));
  const pullMarkOpacity = useMemo(
    () => pull.interpolate({ inputRange: [10, 60], outputRange: [0, 1], extrapolate: 'clamp' }),
    [pull],
  );

  // Load the first page again when the filters change or the list is pulled to refresh.
  useEffect(() => {
    if (!signalsLoaded || !keptRead) return;
    const id = ++requestId.current;
    // The list kept from last time stays on screen (no loader) while the fresh one loads.
    const quiet = showingKept.current;
    if (!quiet) setLoading(true);
    setFailed(false);
    setMoreFailed(false);
    listSignals.current = latestSignals.current;
    fetchProducts(0, filters, seed, listSignals.current)
      .then((page) => {
        if (id !== requestId.current) return;
        setItems((current) => (same(current, page.items) ? current : page.items));
        setNextPage(page.nextPage);
        if (isDefaultList) writeCache('home.list', { seed, items: page.items, nextPage: page.nextPage }, { onPhone: true });
      })
      .catch(() => {
        // With the kept list on screen, a failed refresh just leaves it there.
        if (id === requestId.current && !quiet) setFailed(true);
      })
      .finally(() => {
        // The opening screen can fade away now that Home has something to show.
        markHomeReady();
        showingKept.current = false;
        if (id !== requestId.current) return;
        setLoading(false);
        setRefreshing(false);
      });
  }, [filters, seed, attempt, signalsLoaded, keptRead, isDefaultList]);

  // "Trending", "Sale" and "New arrivals", loaded again (and the last two reshuffled) when the list is pulled to refresh.
  useEffect(() => {
    if (!keptRead) return;
    let current = true;
    Promise.all([fetchTrending(), fetchNewArrivals(seed), fetchOnSale(seed)]).then(([hot, fresh, onSale]) => {
      if (!current) return;
      setTrending((shown) => (same(shown, hot) ? shown : hot));
      setNewArrivals((shown) => (same(shown, fresh) ? shown : fresh));
      setSale((shown) => (same(shown, onSale) ? shown : onSale));
      writeCache('home.rails', { trending: hot, newArrivals: fresh, sale: onSale }, { onPhone: true });
    }).catch(() => {});
    return () => {
      current = false;
    };
  }, [seed, keptRead]);

  // "Flash sale", loaded again when the list is pulled to refresh.
  useEffect(() => {
    let current = true;
    fetchFlashSale()
      .then((fresh) => {
        if (current) setFlashSale((shown) => (same(shown, fresh) ? shown : fresh));
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [seed]);

  // The banners at the top (from the admin site), loaded again when the list is pulled to refresh.
  useEffect(() => {
    if (!keptRead) return;
    let current = true;
    fetchBanners()
      .then((fresh) => {
        if (!current) return;
        setBanners((shown) => (same(shown, fresh) ? shown : fresh));
        writeCache('home.banners', fresh, { onPhone: true });
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [seed, keptRead]);

  // "From stores you saved", loaded again when a store is saved or removed. With no saved store it stays hidden.
  useEffect(() => {
    if (!keptRead) return;
    let current = true;
    fetchFromSavedStores(storeIds)
      .then((products) => {
        if (current) setFromSavedStores(products);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [storeIds, seed, keptRead]);

  // Reload "Recently viewed" whenever a product is opened, and when Home is pulled to refresh.
  useEffect(() => {
    if (!keptRead) return;
    let current = true;
    fetchProductsByIds(viewedIds)
      .then((products) => {
        if (current) setRecent(products);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [viewedIds, seed, keptRead]);

  function loadMore() {
    if (loading || nextPage === null) return;
    const id = ++requestId.current;
    setLoading(true);
    setMoreFailed(false);
    fetchProducts(nextPage, filters, seed, listSignals.current)
      .then((page) => {
        if (id !== requestId.current) return;
        setItems((current) => addNewItems(current, page.items));
        setNextPage(page.nextPage);
      })
      .catch(() => {
        if (id === requestId.current) setMoreFailed(true);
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
    (filters.sort === 'random' ? 0 : 1) +
    filters.sizes.length +
    filters.categoryIds.length +
    (filters.gender === null ? 0 : 1) +
    (filters.minPrice === null ? 0 : 1) +
    (filters.maxPrice === null ? 0 : 1) +
    (filters.onSale ? 1 : 0);
  const filterColor = activeFilters > 0 ? '#FFFFFF' : colors.text;
  // The sideways rows don't follow the filters, so they are hidden while filters are on.
  const rows = buildRows(items, activeFilters === 0);

  function openSection(kind: SectionKind) {
    router.push({ pathname: '/section/[kind]', params: { kind } });
  }


  function renderRow({ item: row, index }: { item: Row; index: number }) {
    if (row.kind === 'products') {
      return (
        <View style={styles.row}>
          {row.items.map((product, column) => (
            <ProductCard
              key={product.id}
              product={product}
              width={cardWidth}
              tour={index === 0 && column === 0}
              showRating={false}
            />
          ))}
        </View>
      );
    }

    if (row.kind === 'newArrivals') {
      return (
        <ProductRail
          icon="sparkles"
          title={t('newArrivalsTitle')}
          products={newArrivals}
          onSeeAll={() => openSection('new-arrivals')}
          showRating={false}
        />
      );
    }

    if (row.kind === 'sale') {
      return (
        <ProductRail
          icon="pricetag"
          title={t('saleTitle')}
          products={sale}
          onSeeAll={() => openSection('sale')}
          showRating={false}
        />
      );
    }

    if (row.kind === 'trending') {
      return (
        <ProductRail
          icon="flame"
          title={t('trendingTitle')}
          products={trending}
          onSeeAll={() => openSection('trending')}
          showRating={false}
        />
      );
    }
    return (
      <ProductRail
        icon="storefront"
        title={t('savedStoresTitle')}
        products={fromSavedStores}
        onSeeAll={() => openSection('saved-stores')}
        showRating={false}
      />
    );
  }

  return (
    <View style={[styles.screen, { backgroundColor: colors.background, paddingTop: insets.top }]}>
      <View style={styles.header}>
        <Text style={[styles.title, { color: colors.text }]}>{t('appName')}</Text>
        <Pressable
          ref={tourTarget('filters')}
          onPress={() => setShowFilters(true)}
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

      <View style={styles.listArea}>
        {/* On iPhone, pulling the list down uncovers this M; its line runs while Home refreshes.
            Android draws its own circle over the list instead. */}
        {Platform.OS === 'ios' && (
          <Animated.View style={[styles.pullMark, { opacity: pullMarkOpacity }]}>
            <MarkLoader size={34} running={refreshing} />
          </Animated.View>
        )}
        <FlatList
          ref={listRef}
          data={rows}
          keyExtractor={(row) => row.key}
          renderItem={renderRow}
          contentContainerStyle={[styles.list, { paddingBottom: tabBarSpace }]}
          onEndReached={loadMore}
          onEndReachedThreshold={0.5}
          onScroll={(event) => {
            scrolled.current = event.nativeEvent.contentOffset.y;
            pull.setValue(-event.nativeEvent.contentOffset.y);
          }}
          scrollEventThrottle={16}
          refreshControl={
            <RefreshControl
              refreshing={refreshing}
              onRefresh={refresh}
              tintColor={Platform.OS === 'ios' ? 'transparent' : colors.tint}
              colors={[colors.tint]}
            />
          }
          ListHeaderComponent={
            <View>
              {/* Like the sideways rows, hidden while filters are on. */}
              {activeFilters === 0 && (
                <HomeBanners banners={banners} flashSale={flashSale} width={width - GUTTER * 2} />
              )}
              <RecentlyViewed products={recent} />
              <Text style={[styles.section, { color: colors.text, textAlign: 'left' }]}>{t('forYou')}</Text>
            </View>
          }
          ListEmptyComponent={
            loading ? (
              <SkeletonGrid cardWidth={cardWidth} />
            ) : failed ? (
              <ErrorState onRetry={() => setAttempt((n) => n + 1)} />
            ) : isDefaultList ? (
              <EmptyState icon="shirt-outline" title={t('noProductsYet')} hint={t('noProductsYetHint')} />
            ) : (
              <EmptyState
                icon="search-outline"
                title={t('noProducts')}
                hint={t('noProductsHint')}
                action={{ label: t('clearFilters'), onPress: () => setFilters(EMPTY_FILTERS) }}
              />
            )
          }
          ListFooterComponent={
            loading && !refreshing ? (
              <MarkLoader style={styles.spinner} />
            ) : moreFailed ? (
              <LoadMoreError onRetry={loadMore} />
            ) : undefined
          }
        />
      </View>

      <AssistantButton />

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
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: GUTTER,
    paddingTop: 12,
    paddingBottom: 8,
  },
  title: {
    fontSize: 32,
    fontWeight: '800',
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
  section: {
    fontSize: 24,
    fontWeight: '800',
    marginTop: 8,
  },
  listArea: {
    flex: 1,
  },
  pullMark: {
    position: 'absolute',
    top: 16,
    left: 0,
    right: 0,
    alignItems: 'center',
  },
  list: {
    gap: 20,
    paddingHorizontal: GUTTER,
    paddingTop: 8,
  },
  row: {
    flexDirection: 'row',
    gap: GAP,
  },
  spinner: {
    marginVertical: 16,
  },
});