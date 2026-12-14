import Ionicons from '@expo/vector-icons/Ionicons';
import { useEffect, useState } from 'react';
import { Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import Chip from '@/components/chip';
import { fetchCategories } from '@/data/products-api';
import {
  EMPTY_FILTERS,
  SHOE_SIZES,
  SIZES,
  type Category,
  type Gender,
  type ProductFilters,
  type Size,
  type SortOrder,
} from '@/data/types';
import { sizeLabel } from '@/data/size-labels';
import type { StringKey } from '@/i18n/strings';
import { useSettings } from '@/settings/settings-context';
import { parseAmount } from '@/utils/format';

const SORT_OPTIONS: { value: SortOrder; label: StringKey }[] = [
  { value: 'random', label: 'sortForYou' },
  { value: 'priceLow', label: 'sortPriceLow' },
  { value: 'priceHigh', label: 'sortPriceHigh' },
  { value: 'newest', label: 'sortNewest' },
  { value: 'rating', label: 'sortRating' },
];
const GENDER_OPTIONS: { value: Gender; label: StringKey }[] = [
  { value: 'women', label: 'genderWomen' },
  { value: 'men', label: 'genderMen' },
];


type Props = {
  filters: ProductFilters;
  onApply: (filters: ProductFilters) => void;
  onClose: () => void;
};

// Adds the value if it isn't chosen yet, removes it if it is.
function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((item) => item !== value) : [...list, value];
}

// Shown only while open, so each time it starts from the filters in use.
export default function FilterSheet({ filters, onApply, onClose }: Props) {
  const { colors, isRTL, language, t } = useSettings();
  const insets = useSafeAreaInsets();
  const [sort, setSort] = useState(filters.sort);
  const [sizes, setSizes] = useState(filters.sizes);
  const [categoryIds, setCategoryIds] = useState(filters.categoryIds);
  const [gender, setGender] = useState(filters.gender);
  const [minText, setMinText] = useState(filters.minPrice === null ? '' : String(filters.minPrice));
  const [maxText, setMaxText] = useState(filters.maxPrice === null ? '' : String(filters.maxPrice));
  const [onSale, setOnSale] = useState(filters.onSale);
  // The categories to choose from, loaded when the sheet opens; without an answer the Category row shows only "All".
  const [categories, setCategories] = useState<Category[]>([]);

  useEffect(() => {
    let current = true;
    fetchCategories()
      .then((list) => {
        if (current) setCategories(list);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, []);
  const textAlign = 'left';

  function apply() {
    let minPrice = parseAmount(minText);
    let maxPrice = parseAmount(maxText);
    if (minPrice !== null && maxPrice !== null && minPrice > maxPrice) {
      [minPrice, maxPrice] = [maxPrice, minPrice];
    }
    onApply({ sort, sizes, categoryIds, gender, minPrice, maxPrice, onSale });
  }

  function clear() {
    onApply(EMPTY_FILTERS);
  }

  return (
    <Modal animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      {/* A modal is drawn outside the app's root view, so it needs its own direction. */}
      <View
        style={[
          styles.sheet,
          {
            backgroundColor: colors.background,
            direction: isRTL ? 'rtl' : 'ltr',
            paddingTop: Platform.OS === 'ios' ? 0 : insets.top,
            paddingBottom: insets.bottom + 12,
          },
        ]}>
        <View style={[styles.header, { borderColor: colors.border }]}>
          <Text style={[styles.title, { color: colors.text }]}>{t('filters')}</Text>
          <Pressable onPress={onClose} hitSlop={12} accessibilityLabel={t('close')}>
            <Ionicons name="close" size={26} color={colors.text} />
          </Pressable>
        </View>

        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          <Text style={[styles.hint, { color: colors.muted, textAlign }]}>{t('chooseMany')}</Text>

          <Text style={[styles.label, { color: colors.text, textAlign }]}>{t('sortBy')}</Text>
          <View style={styles.chips}>
            {SORT_OPTIONS.map((option) => (
              <Chip
                key={option.value}
                label={t(option.label)}
                selected={sort === option.value}
                onPress={() => setSort(option.value)}
              />
            ))}
          </View>
          <Text style={[styles.label, { color: colors.text, textAlign }]}>{t('forWhom')}</Text>
          <View style={styles.chips}>
            <Chip label={t('all')} selected={gender === null} onPress={() => setGender(null)} />
            {GENDER_OPTIONS.map((option) => (
              <Chip
                key={option.value}
                label={t(option.label)}
                selected={gender === option.value}
                onPress={() => setGender(option.value)}
              />
            ))}
          </View>

          {/* Clothes sizes and shoe sizes (35 to 46): a product shows when it has stock in any
              chosen size. Each row's "All" clears only that row's sizes. */}
          {[
            { title: t('clothesSize'), options: SIZES },
            { title: t('shoeSize'), options: SHOE_SIZES },
          ].map(({ title, options }) => {
            const inRow = (size: Size) => (options as readonly Size[]).includes(size);
            return (
              <View key={title} style={styles.group}>
                <Text style={[styles.label, { color: colors.text, textAlign }]}>{title}</Text>
                <View style={styles.chips}>
                  <Chip
                    label={t('all')}
                    selected={!sizes.some(inRow)}
                    onPress={() => setSizes(sizes.filter((size) => !inRow(size)))}
                  />
                  {options.map((option) => (
                    <Chip
                      key={option}
                      label={sizeLabel(option, t)}
                      selected={sizes.includes(option)}
                      onPress={() => setSizes(toggle(sizes, option))}
                    />
                  ))}
                </View>
              </View>
            );
          })}

          <Text style={[styles.label, { color: colors.text, textAlign }]}>{t('category')}</Text>
          <View style={styles.chips}>
            <Chip label={t('all')} selected={categoryIds.length === 0} onPress={() => setCategoryIds([])} />
            {categories.map((category) => (
              <Chip
                key={category.id}
                label={category.name[language]}
                selected={categoryIds.includes(category.id)}
                onPress={() => setCategoryIds(toggle(categoryIds, category.id))}
              />
            ))}
          </View>

          <Text style={[styles.label, { color: colors.text, textAlign }]}>{t('price')}</Text>
          <View style={styles.priceRow}>
            <TextInput
              value={minText}
              onChangeText={setMinText}
              placeholder={t('priceFrom')}
              placeholderTextColor={colors.muted}
              keyboardType="number-pad"
              style={[styles.priceInput, { color: colors.text, backgroundColor: colors.card, textAlign }]}
            />
            <TextInput
              value={maxText}
              onChangeText={setMaxText}
              placeholder={t('priceTo')}
              placeholderTextColor={colors.muted}
              keyboardType="number-pad"
              style={[styles.priceInput, { color: colors.text, backgroundColor: colors.card, textAlign }]}
            />
          </View>
          <View style={styles.chips}>
            <Chip label={t('onSaleOnly')} selected={onSale} onPress={() => setOnSale(!onSale)} />
          </View>
        </ScrollView>

        <View style={styles.footer}>
          <Pressable onPress={clear} style={[styles.button, { borderColor: colors.border }]}>
            <Text style={[styles.buttonText, { color: colors.text }]}>{t('clear')}</Text>
          </Pressable>
          <Pressable onPress={apply} style={[styles.button, { backgroundColor: colors.tint, borderColor: colors.tint }]}>
            <Text style={[styles.buttonText, { color: '#FFFFFF' }]}>{t('showResults')}</Text>
          </Pressable>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  sheet: {
    flex: 1,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    padding: 16,
    borderBottomWidth: 1,
  },
  title: {
    fontSize: 18,
    fontWeight: '600',
  },
  body: {
    gap: 12,
    padding: 16,
  },
  // A title with its chips, spaced like the rest of the sheet.
  group: {
    gap: 12,
  },
  hint: {
    fontSize: 14,
  },
  label: {
    fontSize: 16,
    fontWeight: '600',
    marginTop: 8,
  },
  chips: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
  },
  priceRow: {
    flexDirection: 'row',
    gap: 12,
  },
  priceInput: {
    flex: 1,
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 16,
  },
  footer: {
    flexDirection: 'row',
    gap: 12,
    paddingHorizontal: 16,
    paddingTop: 12,
  },
  button: {
    flex: 1,
    alignItems: 'center',
    borderWidth: 1,
    borderRadius: 10,
    paddingVertical: 12,
  },
  buttonText: {
    fontSize: 16,
    fontWeight: '600',
  },
});