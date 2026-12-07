import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { FlatList, Pressable, StyleSheet, Text, View } from 'react-native';

import ProductCard from '@/components/product-card';
import type { ProductCardItem } from '@/data/types';
import { SECTION, SECTION_SHADOW } from '@/constants/colors';
import { useSettings } from '@/settings/settings-context';

const CARD_WIDTH = 150;

type Props = {
  products: ProductCardItem[];
};

// The dark "Recently viewed" box on Home, laid out like the Shop app's: a small line on top,
// a row of product cards that scrolls sideways and runs off the edge, then the big title
// with a round arrow that opens the full list.
export default function RecentlyViewed({ products }: Props) {
  const { isRTL, t } = useSettings();

  if (products.length === 0) {
    return null;
  }

  return (
    // Reseda green, like the other sections on Home.
    <View style={[styles.box, { backgroundColor: SECTION }]}>
      <Text style={[styles.small, { textAlign: 'left' }]}>{t('jumpBackIn')}</Text>

      {/* A sideways list only flips properly with the phone's own right-to-left setting,
          so it stays left-to-right and is mirrored ("inverted") for Arabic instead. */}
      <FlatList
        horizontal
        inverted={isRTL}
        data={products}
        keyExtractor={(item) => item.id}
        showsHorizontalScrollIndicator={false}
        style={styles.list}
        contentContainerStyle={styles.listContent}
        renderItem={({ item }) => (
          // The same card as the other sections, with white text on the dark box.
          <View style={{ direction: isRTL ? 'rtl' : 'ltr' }}>
            {/* On Home, so no stars. */}
            <ProductCard product={item} width={CARD_WIDTH} onDark showRating={false} />
          </View>
        )}
      />

      <View style={styles.bottom}>
        <Text style={[styles.big, { textAlign: 'left' }]}>{t('recentlyViewed')}</Text>
        <Pressable
          onPress={() => router.push('/recently-viewed')}
          hitSlop={8}
          accessibilityLabel={t('recentlyViewed')}
          style={styles.arrow}>
          <Ionicons name={isRTL ? 'arrow-back' : 'arrow-forward'} size={20} color="#FFFFFF" />
        </Pressable>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    borderRadius: 28,
    paddingTop: 16,
    paddingBottom: 20,
    marginBottom: 12,
    boxShadow: SECTION_SHADOW,
  },
  small: {
    color: '#FFFFFF',
    fontSize: 15,
    paddingHorizontal: 18,
  },
  list: {
    direction: 'ltr',
    marginTop: 32,
    marginBottom: 36,
  },
  // Space only at the start, so the last cards run off the box's edge.
  listContent: {
    gap: 12,
    paddingStart: 18,
  },
  bottom: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingHorizontal: 18,
  },
  big: {
    flex: 1,
    color: '#FFFFFF',
    fontSize: 30,
    fontWeight: '700',
  },
  arrow: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 38,
    height: 38,
    borderRadius: 19,
    backgroundColor: 'rgba(255, 255, 255, 0.25)',
  },
});