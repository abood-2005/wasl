import { StyleSheet, Text, View, type TextStyle } from 'react-native';

import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';

// The sale red, in light and dark mode (white text on it).
export const SALE_COLOR = '#C0392B';

// On sale: a price before the sale that is more than today's.
export function isOnSale(product: { price: number; wasPrice?: number | null }): boolean {
  return typeof product.wasPrice === 'number' && product.wasPrice > product.price;
}

// "27% off" from 30,000 down to 22,000 (rounded down, so it never says more than it is).
export function percentOff(price: number, wasPrice: number): number {
  return Math.floor(((wasPrice - price) / wasPrice) * 100);
}

type Props = {
  price: number;
  wasPrice?: number | null;
  // The price's own style (size, weight); the price before the sale is smaller and faded.
  style: TextStyle;
  color: string;
  mutedColor: string;
  // The product page: also "27% off" after the prices.
  showPercent?: boolean;
  // Keep the price in `color` on sale too: on the green section boxes, red is hard to read.
  keepColor?: boolean;
};

// The price; on sale, in red with the price before the sale crossed out next to it.
export default function PriceTag({ price, wasPrice, style, color, mutedColor, showPercent = false, keepColor = false }: Props) {
  const { t } = useSettings();
  const currency = t('currency');
  if (!isOnSale({ price, wasPrice })) {
    return <Text style={[style, { color, textAlign: 'left' }]}>{formatPrice(price, currency)}</Text>;
  }
  const was = wasPrice as number;
  const fontSize = style.fontSize ?? 16;
  return (
    <View style={styles.row}>
      <Text style={[style, { color: keepColor ? color : SALE_COLOR, textAlign: 'left' }]}>{formatPrice(price, currency)}</Text>
      <Text
        style={[styles.was, { color: mutedColor, fontSize: Math.round(fontSize * 0.75) }]}
        accessibilityLabel={`${t('saleWasPrice')} ${formatPrice(was, currency)}`}>
        {formatPrice(was, currency)}
      </Text>
      {showPercent && (
        <View style={styles.percent}>
          <Text style={styles.percentText}>{t('salePercent').replace('{n}', String(percentOff(price, was)))}</Text>
        </View>
      )}
    </View>
  );
}

// The small red label on a product's photo: how much less it is, such as "-27%". At least
// 1%, so a small sale never shows "-0%". Kept left to right in Arabic too (the isolate marks).
export function SaleBadge({ price, wasPrice }: { price: number; wasPrice: number }) {
  const { t } = useSettings();
  const percent = Math.max(1, percentOff(price, wasPrice));
  return (
    <View style={styles.badge} accessibilityLabel={t('salePercent').replace('{n}', String(percent))}>
      <Text style={styles.badgeText}>{`\u2066-${percent}%\u2069`}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'baseline',
    columnGap: 6,
  },
  was: {
    textDecorationLine: 'line-through',
    fontWeight: '500',
  },
  percent: {
    alignSelf: 'center',
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: 999,
    backgroundColor: SALE_COLOR,
  },
  percentText: {
    color: '#FFFFFF',
    fontSize: 13,
    fontWeight: '700',
  },
  badge: {
    paddingHorizontal: 9,
    paddingVertical: 3,
    borderRadius: 999,
    backgroundColor: SALE_COLOR,
  },
  badgeText: {
    color: '#FFFFFF',
    fontSize: 12,
    fontWeight: '700',
  },
});
