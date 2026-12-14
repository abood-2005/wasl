import Ionicons from '@expo/vector-icons/Ionicons';
import type { ComponentProps, ReactNode } from 'react';
import { FlatList, Pressable, StyleSheet, Text, View } from 'react-native';

import ProductCard from '@/components/product-card';
import type { ProductCardItem } from '@/data/types';
import { SECTION, SECTION_SHADOW } from '@/constants/colors';
import { useSettings } from '@/settings/settings-context';

const CARD_WIDTH = 170;
// The section boxes are Reseda green in light and dark mode,
// so everything inside them is white.
const BOX_COLOR = SECTION;

type Props = {
  icon: ComponentProps<typeof Ionicons>['name'];
  title: string;
  products: ProductCardItem[];
  // Opens the section's full list (the round arrow next to the title).
  onSeeAll?: () => void;
  // Off on Home, where the cards show no stars.
  showRating?: boolean;
  // Under the title, such as the Flash sale's countdown.
  note?: ReactNode;
  // A round "add to cart" button on each card in stock ("Complete the look").
  onQuickAdd?: (product: ProductCardItem) => void;
};

// A titled row of products that scrolls sideways, placed between the rows of Home's grid.
export default function ProductRail({ icon, title, products, onSeeAll, showRating = true, note, onQuickAdd }: Props) {
  const { isRTL, t } = useSettings();

  if (products.length === 0) {
    return null;
  }

  return (
    <View style={styles.box}>
      <View style={styles.heading}>
        <View style={styles.icon}>
          <Ionicons name={icon} size={20} color="#FFFFFF" />
        </View>
        <View style={styles.titleBox}>
          <Text style={[styles.title, { textAlign: 'left' }]}>{title}</Text>
          {note}
        </View>
        {onSeeAll && (
          <Pressable onPress={onSeeAll} hitSlop={8} accessibilityLabel={title} style={styles.arrow}>
            <Ionicons name={isRTL ? 'arrow-back' : 'arrow-forward'} size={20} color="#FFFFFF" />
          </Pressable>
        )}
      </View>

      {/* Like the Recently viewed row: left-to-right, mirrored ("inverted") for Arabic. */}
      <FlatList
        horizontal
        inverted={isRTL}
        data={products}
        keyExtractor={(item) => item.id}
        showsHorizontalScrollIndicator={false}
        style={styles.list}
        contentContainerStyle={styles.listContent}
        renderItem={({ item }) => (
          <View style={{ direction: isRTL ? 'rtl' : 'ltr' }}>
            <ProductCard product={item} width={CARD_WIDTH} onDark showRating={showRating} />
            {onQuickAdd && item.stock > 0 && (
              <Pressable
                onPress={() => onQuickAdd(item)}
                hitSlop={6}
                accessibilityRole="button"
                accessibilityLabel={`${t('addToCart')}: ${item.name}`}
                style={styles.quickAdd}>
                <Ionicons name="bag-add" size={20} color="#FFFFFF" />
              </Pressable>
            )}
          </View>
        )}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  // Roomier than the grid around it, like the boxes in the Shop app: wide rounded corners,
  // more padding inside and a soft shadow, with extra space above and below.
  box: {
    // Space between the title and the products.
    gap: 26,
    marginVertical: 12,
    borderRadius: 32,
    paddingTop: 24,
    // Space under the products, down to the box's bottom edge.
    paddingBottom: 32,
    backgroundColor: BOX_COLOR,
    boxShadow: SECTION_SHADOW,
  },
  heading: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingHorizontal: 20,
  },
  icon: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 40,
    height: 40,
    borderRadius: 20,
    backgroundColor: 'rgba(255, 255, 255, 0.2)',
  },
  titleBox: {
    flex: 1,
    gap: 2,
  },
  title: {
    color: '#FFFFFF',
    fontSize: 22,
    fontWeight: '800',
  },
  arrow: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 38,
    height: 38,
    borderRadius: 19,
    backgroundColor: 'rgba(255, 255, 255, 0.2)',
  },
  // On the card's photo, at its top end: the sale badge is at the top start, the heart at the
  // bottom end.
  quickAdd: {
    position: 'absolute',
    top: 10,
    end: 10,
    alignItems: 'center',
    justifyContent: 'center',
    width: 40,
    height: 40,
    borderRadius: 20,
    backgroundColor: BOX_COLOR,
    borderWidth: 2,
    borderColor: '#FFFFFF',
  },
  list: {
    direction: 'ltr',
  },
  listContent: {
    gap: 16,
    paddingHorizontal: 20,
  },
});