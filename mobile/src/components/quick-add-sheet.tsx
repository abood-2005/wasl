import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { useState } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useCart } from '@/cart/cart-context';
import Chip from '@/components/chip';
import ColorPicker from '@/components/color-picker';
import PriceTag from '@/components/price-tag';
import QuantityStepper from '@/components/quantity-stepper';
import type { Color } from '@/data/colors';
import { sizeLabel } from '@/data/size-labels';
import { piecesLeft } from '@/data/stock';
import { sizesOf, type ProductCardItem, type Size } from '@/data/types';
import { useSettings } from '@/settings/settings-context';
import { successFeedback } from '@/utils/haptics';

type Props = {
  // The product to add; null keeps the sheet closed.
  product: ProductCardItem | null;
  // The store is closed to orders for now: nothing goes into the cart.
  storeClosed: boolean;
  onClose: () => void;
  // After the pieces went into the cart.
  onAdded: () => void;
};

// "Complete the look"'s quick add: a small sheet over the product page to choose a product's
// colour, size and quantity and add it to the cart, so the whole outfit goes in without
// leaving the page. Only colours and sizes in stock can be chosen.
export default function QuickAddSheet({ product, storeClosed, onClose, onAdded }: Props) {
  return (
    <Modal visible={product !== null} transparent animationType="slide" onRequestClose={onClose}>
      {/* A new sheet for each product, so its choices start empty. */}
      {product && (
        <Sheet key={product.id} product={product} storeClosed={storeClosed} onClose={onClose} onAdded={onAdded} />
      )}
    </Modal>
  );
}

function Sheet({
  product,
  storeClosed,
  onClose,
  onAdded,
}: {
  product: ProductCardItem;
  storeClosed: boolean;
  onClose: () => void;
  onAdded: () => void;
}) {
  const { colors, t } = useSettings();
  const insets = useSafeAreaInsets();
  const { addItem } = useCart();
  const colorOptions = product.colors ?? null;
  // One colour: chosen already.
  const [color, setColor] = useState<Color | null>(colorOptions?.length === 1 ? colorOptions[0].color : null);
  const [size, setSize] = useState<Size | null>(null);
  const [quantity, setQuantity] = useState(1);

  const chosenColor = colorOptions?.find((option) => option.color === color) ?? null;
  const sizeStock = colorOptions ? (chosenColor?.sizeStock ?? (chosenColor ? null : product.sizeStock)) : product.sizeStock;
  const needsColor = colorOptions !== null && chosenColor === null;
  const needsSize = sizeStock !== null && size === null;
  const left = piecesLeft(product, sizeStock ? size : null, chosenColor?.color ?? null);
  const canAdd = !storeClosed && product.stock > 0 && !needsColor && !needsSize && left > 0;
  const photo = chosenColor?.photo ?? product.photo;

  function chooseColor(option: Color) {
    setColor(option);
    const next = colorOptions?.find((other) => other.color === option);
    // Another colour keeps the size if it has it in stock.
    if (next?.sizeStock && size && !next.sizeStock[size]) setSize(null);
    setQuantity(1);
  }

  function chooseSize(option: Size) {
    if (!sizeStock?.[option]) return;
    setSize(option);
    setQuantity(1);
  }

  function add() {
    if (!canAdd) return;
    addItem(
      { productId: product.id, size: sizeStock ? size : null, color: chosenColor?.color ?? null, quantity },
      left,
    );
    successFeedback();
    onAdded();
  }

  const buttonText = storeClosed || product.stock === 0
    ? t('soldOut')
    : needsColor
      ? t('chooseColor')
      : needsSize
        ? t('chooseSize')
        : t('addToCart');

  return (
    <View style={styles.backdrop}>
      <Pressable style={StyleSheet.absoluteFill} onPress={onClose} accessibilityLabel={t('close')} />
      <View
        style={[
          styles.sheet,
          { backgroundColor: colors.background, paddingBottom: insets.bottom + 16, borderColor: colors.border },
        ]}>
        <View style={[styles.handle, { backgroundColor: colors.border }]} />
        <View style={styles.top}>
          {photo ? (
            <Image source={photo} style={styles.photo} contentFit="cover" />
          ) : (
            <View style={[styles.photo, { backgroundColor: colors.card }]} />
          )}
          <View style={styles.topText}>
            <Text numberOfLines={2} style={[styles.name, { color: colors.text, textAlign: 'left' }]}>
              {product.name}
            </Text>
            <PriceTag
              price={product.price}
              wasPrice={product.wasPrice}
              style={styles.price}
              color={colors.text}
              mutedColor={colors.muted}
            />
          </View>
          <Pressable onPress={onClose} hitSlop={12} accessibilityLabel={t('close')}>
            <Ionicons name="close" size={24} color={colors.text} />
          </Pressable>
        </View>

        <ScrollView style={styles.body} contentContainerStyle={styles.bodyContent}>
          {colorOptions && colorOptions.length > 0 && (
            <ColorPicker options={colorOptions} selected={color} onSelect={chooseColor} />
          )}
          {sizeStock && (
            <View style={styles.section}>
              <Text style={[styles.label, { color: colors.text, textAlign: 'left' }]}>{t('size')}</Text>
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
            </View>
          )}
          {canAdd && left > 1 && (
            <View style={styles.section}>
              <Text style={[styles.label, { color: colors.text, textAlign: 'left' }]}>{t('quantity')}</Text>
              <QuantityStepper value={quantity} max={left} onChange={setQuantity} />
            </View>
          )}
        </ScrollView>

        <Pressable
          onPress={add}
          disabled={!canAdd}
          accessibilityRole="button"
          style={[styles.button, { backgroundColor: canAdd ? colors.tint : colors.border }]}>
          <Ionicons name="bag-add-outline" size={20} color="#FFFFFF" />
          <Text style={styles.buttonText}>{buttonText}</Text>
        </Pressable>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    justifyContent: 'flex-end',
    backgroundColor: 'rgba(0, 0, 0, 0.4)',
  },
  sheet: {
    maxHeight: '80%',
    gap: 16,
    paddingHorizontal: 20,
    paddingTop: 10,
    borderTopLeftRadius: 24,
    borderTopRightRadius: 24,
    borderWidth: StyleSheet.hairlineWidth,
  },
  handle: {
    alignSelf: 'center',
    width: 40,
    height: 5,
    borderRadius: 3,
  },
  top: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 14,
  },
  photo: {
    width: 76,
    height: 96,
    borderRadius: 12,
  },
  topText: {
    flex: 1,
    gap: 6,
  },
  name: {
    fontSize: 17,
    fontWeight: '700',
  },
  price: {
    fontSize: 18,
    fontWeight: '800',
  },
  body: {
    flexGrow: 0,
  },
  bodyContent: {
    gap: 18,
  },
  section: {
    gap: 10,
  },
  label: {
    fontSize: 16,
    fontWeight: '700',
  },
  chips: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
  },
  button: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    height: 54,
    borderRadius: 27,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 17,
    fontWeight: '700',
  },
});
