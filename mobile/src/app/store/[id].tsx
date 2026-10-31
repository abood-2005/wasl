import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router, useLocalSearchParams } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useEffect, useRef, useState, type ComponentProps } from 'react';
import {
  ActivityIndicator,
  FlatList,
  Pressable,
  Share,
  StyleSheet,
  Text,
  TextInput,
  useWindowDimensions,
  View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import CartButton from '@/components/cart-button';
import ProductCard from '@/components/product-card';
import ErrorState, { LoadMoreError } from '@/components/error-state';
import { SkeletonBlock, SkeletonGrid } from '@/components/skeleton';
import StoreRating from '@/components/store-rating';
import { fetchBestSellers, fetchStore, fetchStoreProducts } from '@/data/products-api';
import type { ProductCardItem, Store } from '@/data/types';
import { useFavorites } from '@/favorites/favorites-context';
import { useSettings } from '@/settings/settings-context';

type IconName = ComponentProps<typeof Ionicons>['name'];

const GUTTER = 16;
const GAP = 14;
const HERO_HEIGHT = 320;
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
  const { id } = useLocalSearchParams<{ id: string }>();
  const { colors, isRTL, t } = useSettings();
  const { isFavoriteStore, toggleStore } = useFavorites();
  const insets = useSafeAreaInsets();
  const { width } = useWindowDimensions();
  const cardWidth = (width - GUTTER * 2 - GAP) / 2;
  const direction = isRTL ? 'rtl' : 'ltr';
  const textAlign = 'left';

  const [store, setStore] = useState<Store | null>(null);
  const [storeLoading, setStoreLoading] = useState(true);
  const [bestSellers, setBestSellers] = useState<ProductCardItem[]>([]);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchText, setSearchText] = useState('');
  const [query, setQuery] = useState('');
  const [items, setItems] = useState<ProductCardItem[]>([]);
  const [nextPage, setNextPage] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  // Loading the store or its products failed (shows Try again), or the next page did.
  const [failed, setFailed] = useState(false);
  const [moreFailed, setMoreFailed] = useState(false);
  // Raised by Try again, to load once more.
  const [attempt, setAttempt] = useState(0);
  // Each load gets a number; an answer that arrives after a newer load started is ignored.
  const requestId = useRef(0);

  useEffect(() => {
    let current = true;
    setStoreLoading(true);
    setFailed(false);
    Promise.all([fetchStore(id), fetchBestSellers(id)])
      .then(([found, best]) => {
        if (!current) return;
        setStore(found);
        setBestSellers(best);
        setStoreLoading(false);
      })
      .catch(() => {
        if (!current) return;
        setFailed(true);
        setStoreLoading(false);
      });
    return () => {
      current = false;
    };
  }, [id, attempt]);

  // Search this store's products a moment after the customer stops typing.
  useEffect(() => {
    const timer = setTimeout(() => setQuery(searchText.trim()), 300);
    return () => clearTimeout(timer);
  }, [searchText]);

  // Load the first page again when the store or the search words change.
  useEffect(() => {
    const request = ++requestId.current;
    setLoading(true);
    setMoreFailed(false);
    fetchStoreProducts(id, 0, query)
      .then((page) => {
        if (request !== requestId.current) return;
        setItems(page.items);
        setNextPage(page.nextPage);
      })
      .catch(() => {
        if (request === requestId.current) setFailed(true);
      })
      .finally(() => {
        if (request === requestId.current) setLoading(false);
      });
  }, [id, query, attempt]);

  function loadMore() {
    if (loading || nextPage === null) return;
    const request = ++requestId.current;
    setLoading(true);
    setMoreFailed(false);
    fetchStoreProducts(id, nextPage, query)
      .then((page) => {
        if (request !== requestId.current) return;
        setItems((current) => [...current, ...page.items]);
        setNextPage(page.nextPage);
      })
      .catch(() => {
        if (request === requestId.current) setMoreFailed(true);
      })
      .finally(() => {
        if (request === requestId.current) setLoading(false);
      });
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
          <ActivityIndicator color={colors.muted} />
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

  async function share() {
    if (!store) return;
    try {
      await Share.share({ message: `${store.name} · ${t('appName')}\n${store.rating.toFixed(1)} ★ — ${t(store.area)}` });
    } catch {
      // The share sheet failed to open; nothing else to do.
    }
  }

  const header = (
    <View>
      <View style={[styles.hero, { height: HERO_HEIGHT + insets.top }]}>
        <Image source={{ uri: store.photo }} style={StyleSheet.absoluteFill} contentFit="cover" transition={200} />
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
          <View style={styles.area}>
            <Ionicons name="location-outline" size={15} color="#FFFFFF" />
            <Text style={styles.areaText}>{t(store.area)}</Text>
          </View>
        </View>
      </View>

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

      {query === '' && bestSellers.length > 0 && (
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
        {query === '' ? t('allProducts') : t('searchResults')}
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
        ListHeaderComponent={header}
        ListEmptyComponent={
          loading ? (
            <View style={styles.skeletonGrid}>
              <SkeletonGrid cardWidth={cardWidth} rows={2} />
            </View>
          ) : failed ? (
            <ErrorState onRetry={() => setAttempt((n) => n + 1)} />
          ) : (
            <Text style={[styles.message, { color: colors.muted }]}>{t('noStoreProducts')}</Text>
          )
        }
        ListFooterComponent={
          loading ? (
            <ActivityIndicator style={styles.spinner} color={colors.muted} />
          ) : moreFailed ? (
            <LoadMoreError onRetry={loadMore} />
          ) : undefined
        }
      />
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