import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useHeaderHeight } from 'expo-router/react-navigation';
import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Pressable,
  ScrollView,
  Share,
  StyleSheet,
  Text,
  useWindowDimensions,
  View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { track } from '@/analytics/analytics';
import { useCart } from '@/cart/cart-context';
import { pickFromEvent, pickedElsewhere } from '@/cart/event-picks';
import Chip from '@/components/chip';
import ColorPicker from '@/components/color-picker';
import ErrorState from '@/components/error-state';
import PhotoCarousel from '@/components/photo-carousel';
import FlashCountdown from '@/components/flash-countdown';
import { dealFor } from '@/data/bundle-deals';
import PriceTag from '@/components/price-tag';
import QuickAddSheet from '@/components/quick-add-sheet';
import ProductRail from '@/components/product-rail';
import QuantityStepper from '@/components/quantity-stepper';
import RatingStars from '@/components/rating-stars';
import SizeMeasurements from '@/components/size-measurements';
import { SkeletonBlock } from '@/components/skeleton';
import StoreClosed from '@/components/store-closed';
import StoreRating from '@/components/store-rating';
import { COLOR_LABELS, type Color } from '@/data/colors';
import {
  fetchCompleteLook,
  fetchLooksLike,
  fetchMoreFromStore,
  fetchProduct,
  peekProduct,
} from '@/data/products-api';
import { piecesLeft } from '@/data/stock';
import { addStockAlert, listStockAlerts, removeStockAlert } from '@/data/stock-alerts-api';
import { sizeLabel } from '@/data/size-labels';
import { sizesOf, type ProductCardItem, type ProductDetails, type Size } from '@/data/types';
import { useFavorites } from '@/favorites/favorites-context';
import { useRecentlyViewed } from '@/history/recently-viewed-context';
import { thisPhonesPushToken } from '@/notifications/push-token';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';
import { glassHeader } from '@/utils/glass-header';
import { successFeedback } from '@/utils/haptics';
const GUTTER = 16;


// Stock at or below this shows "Only 3 left" on the product page.
const LOW_STOCK = 7;


// A product's one colour in stock, chosen for the customer; null when there are several (or none).
function onlyColor(product: ProductDetails | null): Color | null {
  return product?.colors?.length === 1 && !product.soldOutColors?.length ? product.colors[0].color : null;
}

// One "Notify me" alert of this product: '' for no colour or size.
const alertKey = (color: string, size: string) => `${color}|${size}`;

export default function ProductScreen() {
  // `eventId`: opened from that event's page; adding to the cart counts for the event.
  const { id, eventId } = useLocalSearchParams<{ id: string; eventId?: string }>();
  const { colors, isRTL, t } = useSettings();
  const { addViewed } = useRecentlyViewed();
  const { isFavoriteProduct, toggleProduct } = useFavorites();
  const { addItem } = useCart();
  const insets = useSafeAreaInsets();
  const { width } = useWindowDimensions();
  // On iOS 26 the top bar is glass over the page: the content starts below it (utils/glass-header.ts).
  const headerHeight = useHeaderHeight();
  const top = glassHeader ? { paddingTop: headerHeight + GUTTER } : null;

  // A product opened again in the last few minutes shows at once, then refreshes quietly.
  const [kept] = useState(() => peekProduct(id));
  const [product, setProduct] = useState<ProductDetails | null>(kept);
  const [loading, setLoading] = useState(kept === null);
  const [size, setSize] = useState<Size | null>(null);
  // The chosen colour: none until the customer chooses one (the page opens on the main photo,
  // the one on the product's card), unless the product has only one colour.
  const [color, setColor] = useState<Color | null>(onlyColor(kept));
  const [quantity, setQuantity] = useState(1);
  const [added, setAdded] = useState(false);
  const [more, setMore] = useState<ProductCardItem[]>([]);
  // "Complete the look": shown instead of "More from this store" when there is one.
  const [look, setLook] = useState<ProductCardItem[]>([]);
  // The "Complete the look" product whose quick-add sheet is open.
  const [quickAdd, setQuickAdd] = useState<ProductCardItem | null>(null);
  // A look product went into the cart: the footer keeps its "View cart" button.
  const [lookAdded, setLookAdded] = useState(false);
  const [alike, setAlike] = useState<ProductCardItem[]>([]);
  const [failed, setFailed] = useState(false);
  // Raised by Try again, to load once more.
  const [attempt, setAttempt] = useState(0);
  // The sold-out pieces of this product the phone waits for ("Notify me"), as alertKey()s.
  const [alerts, setAlerts] = useState<Set<string>>(() => new Set());
  const [alertBusy, setAlertBusy] = useState(false);
  // False while another screen is in front of this one: the product's video pauses.
  const [focused, setFocused] = useState(true);
  useFocusEffect(
    useCallback(() => {
      setFocused(true);
      return () => setFocused(false);
    }, []),
  );
  // Opening a product puts it first in "Recently viewed" on Home.
  useEffect(() => {
    if (id) {
      addViewed(id);
      track('product_viewed', { product_id: id });
    }
  }, [id, addViewed]);

  useEffect(() => {
    let current = true;
    // The kept product stays on screen (size and quantity as chosen) while it refreshes.
    const quiet = kept !== null && kept.id === id && attempt === 0;
    if (!quiet) setLoading(true);
    setFailed(false);
    fetchProduct(id)
      .then((result) => {
        if (!current) return;
        setProduct(result);
        if (!quiet) {
          setSize(null);
          setQuantity(1);
        }
        // A colour the product no longer has is no longer chosen.
        setColor((chosen) =>
          result?.colors?.some((option) => option.color === chosen) ||
          result?.soldOutColors?.some((option) => option.color === chosen)
            ? chosen
            : onlyColor(result),
        );
        setLoading(false);
      })
      .catch(() => {
        if (!current) return;
        if (!quiet) setFailed(true);
        setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [id, attempt, kept]);


  // "Complete the look" once the product (and so its store) is known; "More from this store"
  // only when there's no look.
  const storeId = product?.store.id;
  useEffect(() => {
    if (!storeId) return;
    let current = true;
    fetchCompleteLook(id)
      .catch(() => [] as ProductCardItem[])
      .then(async (found) => {
        if (!current) return;
        setLook(found);
        if (found.length >= 2) return;
        const others = await fetchMoreFromStore(storeId, id);
        if (current) setMore(others);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [storeId, id]);

  // What this phone already waits for, so "Notify me" shows as on.
  useEffect(() => {
    const token = thisPhonesPushToken();
    if (!token || !id) return;
    let current = true;
    listStockAlerts(token)
      .then((found) => {
        if (!current) return;
        setAlerts(
          new Set(found.filter((alert) => alert.productId === id).map((alert) => alertKey(alert.color, alert.size))),
        );
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [id]);

  // "Looks like this": products whose photos look like this one, from any store.
  useEffect(() => {
    let current = true;
    fetchLooksLike(id)
      .then((found) => {
        if (current) setAlike(found);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [id]);


  // "Added to cart" and "View cart" show for four seconds, then the button goes back to normal.
  // Meanwhile it adds nothing; another colour, size or quantity brings "Add to cart" back at once.
  useEffect(() => {
    if (!added) return;
    const timer = setTimeout(() => setAdded(false), 4000);
    return () => clearTimeout(timer);
  }, [added]);

  if (loading) {
    // The page's shape in grey while the product loads.
    const photoSize = width - GUTTER * 2;
    return (
      <View style={[styles.screen, styles.content, top, { backgroundColor: colors.background }]}>
        <View style={styles.storeRow}>
          <SkeletonBlock width={56} height={56} radius={28} />
          <View style={styles.storeText}>
            <SkeletonBlock width="50%" height={16} radius={8} />
            <SkeletonBlock width="30%" height={12} radius={6} />
          </View>
        </View>
        <SkeletonBlock width={photoSize} height={photoSize} radius={26} />
        <SkeletonBlock width="70%" height={22} radius={10} />
        <SkeletonBlock width="35%" height={14} radius={7} />
        <SkeletonBlock width="40%" height={26} radius={10} />
      </View>
    );
  }

    if (failed) {
    return <ErrorState fill onRetry={() => setAttempt((n) => n + 1)} />;
  }


  if (!product) {
    return (
      <View style={[styles.center, { backgroundColor: colors.background }]}>
        <Text style={[styles.message, { color: colors.muted }]}>{t('productNotFound')}</Text>
      </View>
    );
  }

  const { store } = product;
  const textAlign = 'left';
  const favorite = isFavoriteProduct(product.id);
  // A product with colours: those in stock, each with its own stock and sizes.
  const colorOptions = product.colors ?? null;
  // And the sold-out ones after them, chosen only for "Notify me".
  const pickerOptions = colorOptions ? [...colorOptions, ...(product.soldOutColors ?? [])] : null;
  const chosenColor = pickerOptions?.find((option) => option.color === color) ?? null;
  const colorSoldOut = chosenColor !== null && chosenColor.stock === 0;
  // The sizes' stock of the chosen colour, or of the whole product; none for a sold-out colour.
  const sizeStock = colorOptions
    ? colorSoldOut
      ? null
      : (chosenColor?.sizeStock ?? product.sizeStock)
    : product.sizeStock;
  const needsColor = colorOptions !== null && chosenColor === null;
  const needsSize = sizeStock !== null && size === null;
  // The most the customer can buy of the chosen size and colour.
  const maxQuantity = piecesLeft(product, sizeStock ? size : null, chosenColor?.color ?? null);
  // A store closed to orders for now (store.paused) takes nothing into the cart.
  const canAdd =
    !store.paused && product.stock > 0 && !needsColor && !needsSize && maxQuantity > 0;
  // "Only 3 left" when 1 to LOW_STOCK pieces are left: of the chosen size once one is picked,
  // otherwise of the chosen colour, otherwise of the whole product.
  const shownStock = sizeStock && size ? (sizeStock[size] ?? 0) : (chosenColor?.stock ?? product.stock);
  const lowStock = shownStock >= 1 && shownStock <= LOW_STOCK;
  // The store's bundle deal for this product; flash sale pieces don't count towards one.
  const bundleDeal =
    product.flashSale || product.store.paused ? null : dealFor(product.id, product.store.bundleDeals);
  // The chosen colour's own photo; the main photo (the card's) until a colour is chosen.
  const photos = chosenColor?.photo ? [chosenColor.photo] : product.photos;
  // "Notify me": the sold-out piece chosen (a colour, a size, or the whole product sold out).
  let waitFor: { color: string; size: string } | null = null;
  if (!store.paused) {
    if (colorSoldOut) waitFor = { color: chosenColor.color, size: '' };
    else if (sizeStock && size && sizeStock[size] === 0) waitFor = { color: chosenColor?.color ?? '', size };
    else if (product.stock === 0 && !chosenColor) waitFor = { color: '', size: '' };
  }
  const waiting = waitFor !== null && alerts.has(alertKey(waitFor.color, waitFor.size));

  function chooseSize(option: Size) {
    setAdded(false);
    setSize(option);
    if (sizeStock) {
      setQuantity((current) => Math.max(1, Math.min(current, sizeStock[option] ?? 0)));
    }
  }

  // Another colour keeps the size if that colour has it, and no more pieces than it has.
  function chooseColor(option: Color) {
    setAdded(false);
    setColor(option);
    const next = pickerOptions?.find((other) => other.color === option);
    if (!next) return;
    if (next.stock === 0) {
      setSize(null);
      return;
    }
    let keptSize = size;
    if (next.sizeStock && size && !next.sizeStock[size]) {
      keptSize = null;
      setSize(null);
    }
    const left = next.sizeStock ? (keptSize ? (next.sizeStock[keptSize] ?? 0) : null) : next.stock;
    if (left !== null) setQuantity((current) => Math.max(1, Math.min(current, left)));
  }

  function chooseQuantity(next: number) {
    setAdded(false);
    setQuantity(next);
  }

  function addToCart() {
    if (!product || !canAdd || added) return;
    addItem(
      {
        productId: product.id,
        size: sizeStock ? size : null,
        color: chosenColor?.color ?? null,
        quantity,
      },
      maxQuantity,
    );
    if (eventId) pickFromEvent(product.id, eventId);
    else pickedElsewhere(product.id);
    successFeedback();
    setAdded(true);
  }

  // Starts or stops waiting for the chosen sold-out piece.
  async function toggleAlert() {
    if (!product || !waitFor || alertBusy) return;
    const token = thisPhonesPushToken();
    if (!token) {
      Alert.alert(t('notifyMe'), t('notifyNeedsNotifications'));
      return;
    }
    const key = alertKey(waitFor.color, waitFor.size);
    const on = !alerts.has(key);
    const alert = { productId: product.id, ...waitFor };
    setAlertBusy(true);
    try {
      if (on) await addStockAlert(token, alert);
      else await removeStockAlert(token, alert);
      setAlerts((current) => {
        const next = new Set(current);
        if (on) next.add(key);
        else next.delete(key);
        return next;
      });
      if (on) {
        successFeedback();
        track('stock_alert_added', { product_id: product.id });
      }
    } catch {
      // Back in stock meanwhile, or no connection: load the product again and say so.
      Alert.alert(t('notifyMe'), t('notifyFailed'));
      setAttempt((n) => n + 1);
    } finally {
      setAlertBusy(false);
    }
  }

  async function share() {
    if (!product) return;
    try {
      await Share.share({
        message: `${product.name} — ${formatPrice(product.price, t('currency'))}\n${store.name} · ${t('appName')}`,
      });
    } catch {
      // The share sheet failed to open; nothing else to do.
    }
  }

  let buttonLabel = `${t('addToCart')} · ${formatPrice(product.price * quantity, t('currency'))}`;
  if (store.paused) {
    buttonLabel = t('storeClosed');
  } else if (product.stock === 0 || colorOptions?.length === 0) {
    buttonLabel = t('soldOut');
  } else if (needsColor) {
    buttonLabel = t('chooseColor');
  } else if (needsSize) {
    buttonLabel = t('chooseSize');
  } else if (added) {
    buttonLabel = t('addedToCart');
  }

  return (
    <View style={[styles.screen, { backgroundColor: colors.background }]}>
      <ScrollView
        contentContainerStyle={[styles.content, top]}
        scrollIndicatorInsets={glassHeader ? { top: headerHeight } : undefined}>
        <Pressable
          onPress={() => router.push({ pathname: '/store/[id]', params: { id: store.id } })}
          accessibilityLabel={store.name}
          style={styles.storeRow}>
          <View style={[styles.storeRing, { borderColor: colors.tint }]}>
            <Image source={store.photo} style={styles.storePhoto} contentFit="cover" />
          </View>
          <View style={styles.storeText}>
            <Text numberOfLines={1} style={[styles.storeName, { color: colors.text, textAlign }]}>
              {store.name}
            </Text>
            <StoreRating rating={store.rating} count={store.ratingCount} />
          </View>
          <Ionicons name={isRTL ? 'chevron-back' : 'chevron-forward'} size={22} color={colors.muted} />
        </Pressable>
        <StoreClosed store={store} />

        {/* A new colour starts at its own first photo. */}
        <PhotoCarousel
          key={chosenColor?.color ?? 'all'}
          photos={photos}
          // A colour's own photo shows alone; the video is the whole product's.
          video={chosenColor?.photo ? null : product.video}
          focused={focused}
          size={width - GUTTER * 2}
        />

        <View style={styles.titleRow}>
          <View style={styles.titleText}>
            <Text style={[styles.name, { color: colors.text, textAlign }]}>{product.name}</Text>
            <RatingStars rating={product.rating} count={product.ratingCount} size={15} />
            {product.ratingCount > 0 && (
              <Pressable
                onPress={() => router.push({ pathname: '/reviews/[id]', params: { id: product.id } })}
                accessibilityRole="button"
                hitSlop={6}
                style={styles.reviewsButton}>
                <Ionicons name="chatbubbles-outline" size={16} color={colors.tint} />
                <Text style={[styles.reviewsText, { color: colors.tint }]}>{t('openReviews')}</Text>
                <Ionicons name={isRTL ? 'chevron-back' : 'chevron-forward'} size={16} color={colors.tint} />
              </Pressable>
            )}
          </View>
          <Pressable
            onPress={() => toggleProduct(product.id)}
            accessibilityLabel={favorite ? t('removeFavorite') : t('addFavorite')}
            style={[styles.roundButton, { borderColor: colors.border, backgroundColor: colors.card }]}>
            <Ionicons
              name={favorite ? 'heart' : 'heart-outline'}
              size={24}
              color={favorite ? colors.accent : colors.text}
            />
          </Pressable>
          <Pressable
            onPress={share}
            accessibilityLabel={t('share')}
            style={[styles.roundButton, { borderColor: colors.border, backgroundColor: colors.card }]}>
            <Ionicons name="share-outline" size={24} color={colors.text} />
          </Pressable>
        </View>

        <PriceTag
          price={product.price}
          wasPrice={product.wasPrice}
          style={styles.price}
          color={colors.text}
          mutedColor={colors.muted}
          showPercent
        />

        {product.flashSale && (
          <View style={styles.flashSale}>
            <Ionicons name="flash" size={16} color={colors.danger} />
            <FlashCountdown endsAt={product.flashSale.endsAt} style={[styles.flashText, { color: colors.danger }]} />
            {product.flashSale.left !== null && (
              <Text style={[styles.flashText, { color: colors.danger }]}>
                {'· '}
                {t('flashLeft').replace('{n}', String(product.flashSale.left))}
              </Text>
            )}
          </View>
        )}

        {bundleDeal && (
          <View style={styles.flashSale}>
            <Ionicons name="pricetags-outline" size={16} color={colors.tint} />
            <Text style={[styles.flashText, { color: colors.tint, textAlign }]}>
              {t('bundleDeal')
                .replace('{n}', String(bundleDeal.minPieces))
                .replace('{percent}', String(bundleDeal.percent))}
            </Text>
          </View>
        )}

        {lowStock && (
          <View style={styles.lowStock}>
            <Ionicons name="flame-outline" size={16} color={colors.danger} />
            <Text style={[styles.lowStockText, { color: colors.danger, textAlign }]}>
              {sizeStock && size
                ? t('onlyLeftInSize').replace('{n}', String(shownStock)).replace('{size}', sizeLabel(size, t))
                : chosenColor
                  ? t('onlyLeftInColor')
                      .replace('{n}', String(shownStock))
                      .replace('{color}', t(COLOR_LABELS[chosenColor.color]))
                  : t('onlyLeft').replace('{n}', String(shownStock))}
            </Text>
          </View>
        )}
        {waitFor && (
          <Text style={[styles.notifyHint, { color: colors.muted, textAlign }]}>
            {waiting ? t('notifyOnHint') : t('notifyHint')}
          </Text>
        )}
        {product.description !== '' && (
          <Text style={[styles.description, { color: colors.text, textAlign }]}>{product.description}</Text>
        )}

        {pickerOptions && pickerOptions.length > 0 && (
          <ColorPicker options={pickerOptions} selected={chosenColor?.color ?? null} onSelect={chooseColor} />
        )}

        {sizeStock && (
          <View style={styles.section}>
            <Text style={[styles.label, { color: colors.text, textAlign }]}>{t('size')}</Text>
            <View style={styles.chips}>
              {sizesOf(sizeStock).map((option) => (
                <Chip
                  key={option}
                  label={sizeLabel(option, t)}
                  selected={size === option}
                  crossedOut={!sizeStock[option]}
                  onPress={() => chooseSize(option)}
                />
              ))}
            </View>
            {product.sizeMeasurements && (
              <SizeMeasurements
                sizeLabel={size ? sizeLabel(size, t) : null}
                values={size ? (product.sizeMeasurements[size] ?? null) : null}
              />
            )}
          </View>
        )}

        {product.stock > 0 && !waitFor && (
          <View style={styles.section}>
            <Text style={[styles.label, { color: colors.text, textAlign }]}>{t('quantity')}</Text>
            <QuantityStepper value={quantity} max={maxQuantity} onChange={chooseQuantity} />
          </View>
        )}

        <ProductRail icon="shirt" title={t('looksLikeThis')} products={alike} />

        {look.length >= 2 ? (
          <ProductRail
            icon="sparkles"
            title={t('completeTheLook')}
            products={look}
            onSeeAll={() => router.push({ pathname: '/store/[id]', params: { id: store.id } })}
            onQuickAdd={store.paused ? undefined : setQuickAdd}
          />
        ) : (
          <ProductRail
            icon="storefront"
            title={t('moreFromStore')}
            products={more}
            onSeeAll={() => router.push({ pathname: '/store/[id]', params: { id: store.id } })}
          />
        )}

      </ScrollView>

      <QuickAddSheet
        product={quickAdd}
        storeClosed={Boolean(store.paused)}
        onClose={() => setQuickAdd(null)}
        onAdded={() => {
          setQuickAdd(null);
          setLookAdded(true);
        }}
      />

      <View
        style={[
          styles.footer,
          { borderColor: colors.border, backgroundColor: colors.background, paddingBottom: insets.bottom + 12 },
        ]}>
        <View style={styles.footerRow}>
          {/* Just added: the way to the cart, so the customer doesn't have to look for it. */}
          {(added || lookAdded) && (
            <Pressable
              onPress={() => router.push('/cart')}
              accessibilityRole="button"
              style={[styles.viewCart, { borderColor: colors.tint }]}>
              <Ionicons name="cart-outline" size={20} color={colors.tint} />
              <Text numberOfLines={1} style={[styles.viewCartText, { color: colors.tint }]}>
                {t('viewCart')}
              </Text>
            </Pressable>
          )}
          {waitFor ? (
            // A sold-out piece is chosen: "Notify me", or already waiting (tap again to stop).
            <Pressable
              onPress={toggleAlert}
              disabled={alertBusy}
              accessibilityRole="button"
              accessibilityState={{ selected: waiting, busy: alertBusy }}
              style={[
                styles.addButton,
                waiting
                  ? { borderWidth: 2, borderColor: colors.tint, backgroundColor: colors.background }
                  : { backgroundColor: colors.tint },
              ]}>
              <Ionicons
                name={waiting ? 'notifications' : 'notifications-outline'}
                size={22}
                color={waiting ? colors.tint : '#FFFFFF'}
              />
              <Text numberOfLines={1} style={[styles.addText, { color: waiting ? colors.tint : '#FFFFFF' }]}>
                {waiting ? t('notifyOn') : t('notifyMe')}
              </Text>
            </Pressable>
          ) : (
            <Pressable
              onPress={addToCart}
              disabled={!canAdd || added}
              style={[styles.addButton, { backgroundColor: canAdd ? colors.tint : colors.surface }]}>
              {added && <Ionicons name="checkmark" size={22} color="#FFFFFF" />}
              {/* Beside "View cart" the label has less room: smaller letters, never cut off. */}
              <Text
                numberOfLines={1}
                adjustsFontSizeToFit
                minimumFontScale={0.7}
                style={[styles.addText, { color: canAdd ? '#FFFFFF' : colors.muted }]}>
                {buttonLabel}
              </Text>
            </Pressable>
          )}
        </View>
      </View>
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
    padding: 24,
  },
  message: {
    fontSize: 16,
    textAlign: 'center',
  },
  content: {
    gap: 18,
    padding: GUTTER,
    paddingBottom: 32,
  },
  storeRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  storeRing: {
    padding: 2,
    borderWidth: 2,
    borderRadius: 32,
  },
  storePhoto: {
    width: 52,
    height: 52,
    borderRadius: 26,
  },
  storeText: {
    flex: 1,
    gap: 2,
  },
  storeName: {
    fontSize: 18,
    fontWeight: '700',
  },
  titleRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 10,
  },
  titleText: {
    flex: 1,
    gap: 6,
  },
  name: {
    fontSize: 22,
    fontWeight: '700',
  },
  reviewsButton: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'flex-start',
    gap: 4,
    paddingVertical: 2,
  },
  reviewsText: {
    fontSize: 15,
    fontWeight: '600',
  },
  roundButton: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 50,
    height: 50,
    borderRadius: 25,
    borderWidth: 1,
  },
  price: {
    fontSize: 26,
    fontWeight: '800',
  },
  flashSale: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: 6,
    marginTop: -4,
  },
  flashText: {
    fontSize: 15,
    fontWeight: '700',
  },
  lowStock: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    marginTop: -4,
  },
  lowStockText: {
    fontSize: 15,
    fontWeight: '600',
  },
  notifyHint: {
    fontSize: 15,
    lineHeight: 21,
    marginTop: -4,
  },
  description: {
    fontSize: 16,
    lineHeight: 24,
  },
  section: {
    gap: 10,
  },
  label: {
    fontSize: 17,
    fontWeight: '600',
  },
  chips: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
  },
  footer: {
    borderTopWidth: StyleSheet.hairlineWidth,
    paddingHorizontal: GUTTER,
    paddingTop: 12,
  },
  footerRow: {
    flexDirection: 'row',
    gap: 10,
  },
  addButton: {
    flex: 1.5,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    height: 56,
    borderRadius: 28,
    paddingHorizontal: 12,
  },
  // "View cart" takes the room it needs; "Add to cart" the rest of the row.
  viewCart: {
    flexShrink: 0,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    height: 56,
    borderRadius: 28,
    borderWidth: 2,
    paddingHorizontal: 16,
  },
  viewCartText: {
    fontSize: 16,
    fontWeight: '700',
  },
  addText: {
    flexShrink: 1,
    fontSize: 17,
    fontWeight: '700',
  },
});