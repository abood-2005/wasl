import Ionicons from '@expo/vector-icons/Ionicons';
import type { ComponentProps } from 'react';
import { FlatList, StyleSheet, Text, View } from 'react-native';

import ProductCard from '@/components/product-card';
import type { ProductCardItem } from '@/data/types';
import { useSettings } from '@/settings/settings-context';

const CARD_WIDTH = 170;

type Props = {
  icon: ComponentProps<typeof Ionicons>['name'];
  title: string;
  products: ProductCardItem[];
};

// A titled row of products that scrolls sideways, placed between the rows of Home's grid.
export default function ProductRail({ icon, title, products }: Props) {
  const { colors, isRTL } = useSettings();

  if (products.length === 0) {
    return null;
  }

  return (
    <View style={[styles.box, { backgroundColor: colors.card, borderColor: colors.border }]}>
      <View style={styles.heading}>
        <View style={[styles.icon, { backgroundColor: colors.tint }]}>
          <Ionicons name={icon} size={20} color="#FFFFFF" />
        </View>
        <Text style={[styles.title, { color: colors.text, textAlign: 'left' }]}>{title}</Text>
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
            <ProductCard product={item} width={CARD_WIDTH} />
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
    borderWidth: StyleSheet.hairlineWidth,
    paddingTop: 24,
    // Space under the products, down to the box's bottom edge.
    paddingBottom: 32,
    boxShadow: '0px 6px 18px rgba(0, 0, 0, 0.06)',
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
  },
  title: {
    flex: 1,
    fontSize: 22,
    fontWeight: '800',
  },
  list: {
    direction: 'ltr',
  },
  listContent: {
    gap: 16,
    paddingHorizontal: 20,
  },
});