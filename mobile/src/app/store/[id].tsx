import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router, useLocalSearchParams } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useEffect, useMemo, useRef, useState, type ComponentProps } from 'react';
import {
  Animated,
  FlatList,
  Platform,
  Pressable,
  RefreshControl,
  Share,
  StyleSheet,
  Text,
  TextInput,
  useWindowDimensions,
  View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { rememberStoreLink } from '@/analytics/came-from';
import CartButton from '@/components/cart-button';
import Chip from '@/components/chip';
import ProductCard from '@/components/product-card';
import EmptyState from '@/components/empty-state';
import ErrorState, { LoadMoreError } from '@/components/error-state';
import MarkLoader from '@/components/mark-loader';
import { SkeletonBlock, SkeletonGrid } from '@/components/skeleton';
import StoreClosed from '@/components/store-closed';
import StoreRating from '@/components/store-rating';
import {
  addNewItems,
  fetchBestSellers,
  fetchStore,
  fetchStoreCategories,
  fetchStoreProducts,
} from '@/data/products-api';
import { peekCache, writeCache } from '@/data/cache';
import type { Category, ProductCardItem, Store } from '@/data/types';
import { useFavorites } from '@/favorites/favorites-context';
import { useSettings } from '@/settings/settings-context';

type IconName = ComponentProps<typeof Ionicons>['name'];

const GUTTER = 16;
const GAP = 14;
const HERO_HEIGHT = 320;

// A store page opened again within this long shows at once (as last shown), then refreshes.
const STORE_KEPT_FOR = 10 * 60 * 1000;
type KeptStore = {
  store: Store | null;
  bestSellers: ProductCardItem[];
  categories: Category[];
  items: ProductCardItem[];
  nextPage: number | null;
};

// The store page as last shown; only once both the store and its products have loaded.
function keptStore(id: string): KeptStore | null {
  const kept = peekCache<Partial<KeptStore>>(`store:${id}`, STORE_KEPT_FOR);
  return kept && 'store' in kept && 'items' in kept ? (kept as KeptStore) : null;
}

// Keeps part of the store page (the store's rows, or its products) for next time.
function keepStore(id: string, part: Partial<KeptStore>) {
  const before = peekCache<Partial<KeptStore>>(`store:${id}`, STORE_KEPT_FOR) ?? {};
  writeCache(`store:${id}`, { ...before, ...part });
}
const ROW_CARD_WIDTH = 160;


// A round white button on top of the store's photo.
function PhotoButton({ icon, label, onPress, color }: { icon: IconName; label: string; onPress: () => void; color?: string }) {
  return (
    <Pressable onPress={onPress} accessibilityLabel={label} hitSlop={6} style={styles.photoButton}>
      <Ionicons name={icon} size={22} color={color ?? '#141A17'} />
    </Pressable>
  );
}

export default function StoreScreen() {
  // from=link: opened from the store's own link (backend/store_links.py).
  const { id, from } = useLocalSearchParams<{ id: string; from?: string }>();
  const { colors, isRTL, language, t } = useSettings();
  const { isFavoriteStore, toggleStore } = useFavorites();
  const insets = useSafeAreaInsets();
  const { width } = useWindowDimensions();
  const cardWidth = (width - GUTTER * 2 - GAP) / 2;
  const direction = isRTL ? 'rtl' : 'ltr';
  const textAlign = 'left';

  useEffect(() => {
    if (from === 'link' && id) rememberStoreLink(id);
  }, [from, id]);

  // A store opened again in the last few minutes shows at once, then refreshes quietly.
  const [kept] = useState(() => keptStore(id));
  const [store, setStore] = useState<Store | null>(kept?.store ?? null);
  const [storeLoading, setStoreLoading] = useState(kept === null);
  const [bestSellers, setBestSellers] = useState<ProductCardItem[]>(kept?.bestSellers ?? []);
  const [categories, setCategories] = useState<Category[]>(kept?.categories ?? []);
  // The category chosen from the chips; null shows all of the store's products.
  const [categoryId, setCategoryId] = useState<string | null>(null);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchText, setSearchText] = useState('');
  const [query, setQuery] = useState('');
  const [items, setItems] = useState<ProductCardItem[]>(kept?.items ?? []);
  const [nextPage, setNextPage] = useState<number | null>(kept?.nextPage ?? null);
  const [loading, setLoading] = useState(kept === null);
  // Loading the store or its products failed (shows Try again), or the next page did.
  const [failed, setFailed] = useState(false);
  const [moreFailed, setMoreFailed] = useState(false);
  // Raised by Try again, to load once more.
  const [attempt, setAttempt] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  // Each load gets a number; an answer that arrives after a newer load started is ignored.
  const requestId = useRef(0);
  // How far the page is pulled down past its top; shows the M while refreshing (iPhone), like Home.
  const [pull] = useState(() => new Animated.Value(0));
  const pullMarkOpacity = useMemo(
    () => pull.interpolate({ inputRange: [10, 60], outputRange: [0, 1], extrapolate: 'clamp' }),
    [pull],
  );

  useEffect(() => {
    let current = true;
    // The kept store stays on screen while it refreshes; a failed refresh leaves it there.
    const quiet = kept !== null && attempt === 0;
    if (!quiet) setStoreLoading(true);
    setFailed(false);
    Promise.all([fetchStore(id), fetchBestSellers(id), fetchStoreCategories(id)])
      .then(([found, best, groups]) => {
        if (!current) return;
        setStore(found);
        setBestSellers(best);
        setCategories(groups);
        setStoreLoading(false);
        keepStore(id, { store: found, bestSellers: best, categories: groups });
      })
      .catch(() => {
        if (!current) return;
        if (!quiet) setFailed(true);
        setStoreLoading(false);
      });
    return () => {
      current = false;
    };
  }, [id, attempt, kept]);

  // Search this store's products a moment after the customer stops typing.
  useEffect(() => {
    const timer = setTimeout(() => setQuery(searchText.trim()), 300);
    return () => clearTimeout(timer);
  }, [searchText]);

  // Load the first page again when the store, the search words or the category change.
  useEffect(() => {
    const request = ++requestId.current;
    // All the store's products, as kept: they stay on screen while they refresh.
    const allProducts = query === '' && categoryId === null;
    const quiet = kept !== null && allProducts && attempt === 0;
    if (!quiet) setLoading(true);
    setMoreFailed(false);
    fetchStoreProducts(id, 0, query, categoryId)
      .then((page) => {
        if (request !== requestId.current) return;
        setItems(page.items);
        setNextPage(page.nextPage);
        if (allProducts) keepStore(id, { items: page.items, nextPage: page.nextPage });
      })
      .catch(() => {
        if (request === requestId.current && !quiet) setFailed(true);
      })
      .finally(() => {
        if (request === requestId.current) setLoading(false);
      });
  }, [id, query, categoryId, attempt, kept]);

  function loadMore() {
    if (loading || nextPage === null) return;
    const request = ++requestId.current;
    setLoading(true);
    setMoreFailed(false);
    fetchStoreProducts(id, nextPage, query, categoryId)
      .then((page) => {
        if (request !== requestId.current) return;
        setItems((current) => addNewItems(current, page.items));
        setNextPage(page.nextPage);
      })
      .catch(() => {
        if (request === requestId.current) setMoreFailed(true);
      })
      .finally(() => {
        if (request === requestId.current) setLoading(false);
      });
  }

  // Pulling the page down loads the store, its rows and the first page of products again,
  // keeping what is shown until the new answers arrive (and if they fail).
  function refresh() {
    setRefreshing(true);
    const request = ++requestId.current;
    Promise.all([
      fetchStore(id),
      fetchBestSellers(id),
      fetchStoreCategories(id),
      fetchStoreProducts(id, 0, query, categoryId),
    ])
      .then(([found, best, groups, page]) => {
        setStore(found);
        setBestSellers(best);
        setCategories(groups);
        if (request !== requestId.current) return;
        setItems(page.items);
        setNextPage(page.nextPage);
        setFailed(false);
        setMoreFailed(false);
      })
      .catch(() => {})
      .finally(() => setRefreshing(false));
  }

  function closeSearch() {
    setSearchOpen(false);
    setSearchText('');
  }

  if (storeLoading) {
    // The store's photo and products in grey while the store loads.
    return (
      <View style={[styles.screen, { backgroundColor: colors.background }]}>
        <SkeletonBlock width="100%" height={HERO_HEIGHT + insets.top} radius={28} />
        <View style={styles.skeletonGrid}>
          <SkeletonGrid cardWidth={cardWidth} rows={2} />
        </View>
      </View>
    );
  }

  if (failed && !store) {
    return <ErrorState fill onRetry={() => setAttempt((n) => n + 1)} />;
  }

  if (!store) {
    return (
      <View style={[styles.center, { backgroundColor: colors.background }]}>
        {storeLoading ? (
          <MarkLoader />
        ) : (
          <>
            <Text style={[styles.message, { color: colors.muted }]}>{t('storeNotFound')}</Text>
            <Pressable onPress={() => router.back()} hitSlop={8}>
              <Text style={[styles.backLink, { color: colors.tint }]}>{t('goBack')}</Text>
            </Pressable>
          </>
        )}
      </View>
    );
  }

  const favorite = isFavoriteStore(store.id);
  const chosenCategory = categories.find((category) => category.id === categoryId);
  // "All" first, then the store's categories.
  const chips: (Category | null)[] = [null, ...categories];
  async function share() {
    if (!store) return;
    const area = store.area ? ` — ${t(store.area)}` : '';
    const link = store.shareUrl ? `\n${store.shareUrl}` : '';
    const message = `${store.name} · ${t('appName')}\n${store.rating.toFixed(1)} ★${area}${link}`;
    try {
      await Share.share({ message });
    } catch {
      // The share sheet failed to open; nothing else to do.
    }
  }

  const header = (
    <View>
      <View style={[styles.hero, { height: HERO_HEIGHT + insets.top }]}>
        <Image source={store.photo} style={StyleSheet.absoluteFill} contentFit="cover" transition={200} />
        <View style={[StyleSheet.absoluteFill, styles.shade]} />

        <View style={[styles.topRow, { top: insets.top + 8 }]}>
          <PhotoButton
            icon={isRTL ? 'chevron-forward' : 'chevron-back'}
            label={t('goBack')}
            onPress={() => router.back()}
          />
          <PhotoButton icon="search" label={t('searchInStore')} onPress={() => setSearchOpen(true)} />
          <View style={styles.spacer} />
          <CartButton variant="photo" />
          <PhotoButton
            icon={favorite ? 'heart' : 'heart-outline'}
            color={favorite ? colors.accent : undefined}
            label={favorite ? t('removeFavorite') : t('addFavorite')}
            onPress={() => toggleStore(store.id)}
          />
          <PhotoButton icon="share-outline" label={t('share')} onPress={share} />
        </View>

        <View style={styles.heroText}>
          <Text numberOfLines={2} style={styles.storeName}>
            {store.name}
          </Text>
          <StoreRating rating={store.rating} count={store.ratingCount} size={16} color="#FFFFFF" />
          {store.area && (
            <View style={styles.area}>
              <Ionicons name="location-outline" size={15} color="#FFFFFF" />
              <Text style={styles.areaText}>{t(store.area)}</Text>
            </View>
          )}
        </View>
      </View>

      <StoreClosed store={store} style={styles.closed} />

      {searchOpen && (
        <View style={[styles.searchBox, { backgroundColor: colors.card, borderColor: colors.border }]}>
          <Ionicons name="search" size={18} color={colors.muted} />
          <TextInput
            value={searchText}
            onChangeText={setSearchText}
            autoFocus
            placeholder={t('searchInStore')}
            placeholderTextColor={colors.muted}
            returnKeyType="search"
            style={[styles.searchInput, { color: colors.text, textAlign }]}
          />
          <Pressable onPress={closeSearch} hitSlop={8} accessibilityLabel={t('close')}>
            <Ionicons name="close-circle" size={20} color={colors.muted} />
          </Pressable>
        </View>
      )}

      {/* Choosing a category shows only its products below. */}
      {categories.length > 1 && (
        <FlatList
          horizontal
          inverted={isRTL}
          data={chips}
          keyExtractor={(category) => category?.id ?? 'all'}
          showsHorizontalScrollIndicator={false}
          style={[styles.row, styles.chips]}
          contentContainerStyle={styles.chipsContent}
          renderItem={({ item }) => (
            <View style={{ direction }}>
              <Chip
                label={item ? item.name[language] : t('all')}
                selected={(item?.id ?? null) === categoryId}
                onPress={() => setCategoryId(item?.id ?? null)}
              />
            </View>
          )}
        />
      )}

      {query === '' && categoryId === null && bestSellers.length > 0 && (
        <View style={styles.section}>
          <Text style={[styles.sectionTitle, { color: colors.text, textAlign }]}>{t('mostPurchased')}</Text>
          {/* Like the Recently viewed row: left-to-right, mirrored ("inverted") for Arabic. */}
          <FlatList
            horizontal
            inverted={isRTL}
            data={bestSellers}
            keyExtractor={(item) => item.id}
            showsHorizontalScrollIndicator={false}
            style={styles.row}
            contentContainerStyle={styles.rowContent}
            renderItem={({ item }) => (
              <View style={{ direction }}>
                <ProductCard product={item} width={ROW_CARD_WIDTH} showStore={false} />
              </View>
            )}
          />
        </View>
      )}

      <Text style={[styles.sectionTitle, styles.allTitle, { color: colors.text, textAlign }]}>
        {query !== '' ? t('searchResults') : (chosenCategory?.name[language] ?? t('allProducts'))}
      </Text>
    </View>
  );

  return (
    <View style={[styles.screen, { backgroundColor: colors.background }]}>
      {/* Light status bar text on top of the dark photo. */}
      <StatusBar style="light" />
      <FlatList
        data={items}
        keyExtractor={(item) => item.id}
        numColumns={2}
        columnWrapperStyle={styles.gridRow}
        contentContainerStyle={[styles.list, { paddingBottom: insets.bottom + 32 }]}
        renderItem={({ item }) => <ProductCard product={item} width={cardWidth} showStore={false} />}
        onEndReached={loadMore}
        onEndReachedThreshold={0.5}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
        onScroll={(event) => pull.setValue(-event.nativeEvent.contentOffset.y)}
        scrollEventThrottle={16}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={refresh}
            tintColor={Platform.OS === 'ios' ? 'transparent' : colors.tint}
            colors={[colors.tint]}
          />
        }
        ListHeaderComponent={header}
        ListEmptyComponent={
          loading ? (
            <View style={styles.skeletonGrid}>
              <SkeletonGrid cardWidth={cardWidth} rows={2} />
            </View>
          ) : failed ? (
            <ErrorState onRetry={() => setAttempt((n) => n + 1)} />
          ) : query !== '' || categoryId !== null ? (
            <EmptyState
              icon="search-outline"
              title={t('noStoreProducts')}
              hint={t('noStoreProductsHint')}
              action={{
                label: t('showAllProducts'),
                onPress: () => {
                  setSearchText('');
                  setQuery('');
                  setCategoryId(null);
                },
              }}
            />
          ) : (
            <EmptyState icon="shirt-outline" title={t('noProductsYet')} hint={t('storeNoProductsHint')} />
          )
        }
        ListFooterComponent={
          loading ? (
            <MarkLoader style={styles.spinner} />
          ) : moreFailed ? (
            <LoadMoreError onRetry={loadMore} />
          ) : undefined
        }
      />

      {/* On iPhone, pulling the page down shows this M under the photo's buttons; its line runs
          while the store reloads. Android draws its own circle instead. */}
      {Platform.OS === 'ios' && (
        <Animated.View style={[styles.pullMark, { top: insets.top + 64, opacity: pullMarkOpacity }]}>
          <View style={styles.pullMarkBubble}>
            <MarkLoader size={30} color="#FFFFFF" running={refreshing} />
          </View>
        </Animated.View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
  },
  center: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 16,
    padding: 24,
  },
  message: {
    fontSize: 16,
    textAlign: 'center',
    marginTop: 24,
  },
  backLink: {
    fontSize: 16,
    fontWeight: '600',
  },
  hero: {
    overflow: 'hidden',
    borderBottomLeftRadius: 28,
    borderBottomRightRadius: 28,
  },
  shade: {
    backgroundColor: 'rgba(0, 0, 0, 0.35)',
  },
  topRow: {
    position: 'absolute',
    left: GUTTER,
    right: GUTTER,
    flexDirection: 'row',
    gap: 10,
  },
  spacer: {
    flex: 1,
  },
  pullMark: {
    position: 'absolute',
    left: 0,
    right: 0,
    alignItems: 'center',
    pointerEvents: 'none',
  },
  // A dark round backing, so the white M shows on the photo and on the light page alike.
  pullMarkBubble: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 56,
    height: 56,
    borderRadius: 28,
    backgroundColor: 'rgba(0, 0, 0, 0.35)',
  },
  photoButton: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: 'rgba(255, 255, 255, 0.92)',
  },
  heroText: {
    position: 'absolute',
    left: GUTTER,
    right: GUTTER,
    bottom: 28,
    alignItems: 'center',
    gap: 8,
  },
  storeName: {
    color: '#FFFFFF',
    fontSize: 32,
    fontWeight: '800',
    textAlign: 'center',
  },
  area: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    borderRadius: 14,
    paddingHorizontal: 10,
    paddingVertical: 4,
    backgroundColor: 'rgba(255, 255, 255, 0.2)',
  },
  areaText: {
    color: '#FFFFFF',
    fontSize: 14,
    fontWeight: '600',
  },
  closed: {
    marginHorizontal: GUTTER,
    marginTop: 16,
  },
  searchBox: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    marginHorizontal: GUTTER,
    marginTop: 16,
    borderWidth: StyleSheet.hairlineWidth,
    borderRadius: 14,
    paddingHorizontal: 12,
  },
  searchInput: {
    flex: 1,
    fontSize: 16,
    paddingVertical: 12,
  },
  section: {
    marginTop: 26,
    // Space between the "Most purchased" title and the products.
    gap: 22,
    // Space under the products, before "All products".
    marginBottom: 8,
  },
  sectionTitle: {
    fontSize: 22,
    fontWeight: '800',
    paddingHorizontal: GUTTER,
  },
  allTitle: {
    marginTop: 26,
    marginBottom: 12,
  },
  row: {
    direction: 'ltr',
  },
  rowContent: {
    gap: GAP,
    paddingHorizontal: GUTTER,
  },
  chips: {
    marginTop: 18,
  },
  chipsContent: {
    gap: 8,
    paddingHorizontal: GUTTER,
  },
  list: {
    gap: 20,
  },
  gridRow: {
    gap: GAP,
    paddingHorizontal: GUTTER,
  },
  spinner: {
    marginVertical: 16,
  },
  skeletonGrid: {
    paddingHorizontal: GUTTER,
    paddingTop: 24,
  },
});