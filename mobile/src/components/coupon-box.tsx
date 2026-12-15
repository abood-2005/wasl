import Ionicons from '@expo/vector-icons/Ionicons';
import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { useAuth } from '@/auth/auth-context';
import { ApiError } from '@/data/api-client';
import {
  checkCoupon,
  couponDiscount,
  fetchFirstOrderCoupon,
  type Coupon,
  type FirstOrderCoupon,
} from '@/data/coupons-api';
import type { StringKey } from '@/i18n/strings';
import { orderProblem } from '@/orders/order-problems';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';

type Props = {
  storeId: string;
  // The products' price, before delivery; the discount comes off this.
  subtotal: number;
  coupon: Coupon | null;
  onChange: (coupon: Coupon | null) => void;
};

// The API's reason (expired, used up, …); anything else, such as no internet: try again.
function couponError(problem: unknown, t: (key: StringKey) => string): string {
  return problem instanceof ApiError && problem.code?.startsWith('coupon_')
    ? orderProblem(problem, t)
    : t('couponFailed');
}

// The checkout's coupon code: typed in and checked, then shown with what it saves until removed.
// A customer with a first-order code (sent in a reminder) sees it above, with a button that adds it.
export default function CouponBox({ storeId, subtotal, coupon, onChange }: Props) {
  const { colors, t } = useSettings();
  const { customer } = useAuth();
  const [code, setCode] = useState('');
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState('');
  const [firstOrder, setFirstOrder] = useState<FirstOrderCoupon | null>(null);

  useEffect(() => {
    if (!customer) return;
    let current = true;
    fetchFirstOrderCoupon(customer.token)
      .then((found) => {
        if (current) setFirstOrder(found);
      })
      // Without it, the code can still be typed in.
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [customer]);

  async function apply(typed: string = code) {
    if (typed.trim() === '' || checking || !customer) return;
    setChecking(true);
    setError('');
    try {
      onChange(await checkCoupon(customer.token, storeId, typed, subtotal));
      setCode('');
    } catch (problem) {
      setError(couponError(problem, t));
    }
    setChecking(false);
  }

  if (coupon) {
    return (
      <View style={[styles.applied, { backgroundColor: colors.surface }]}>
        <Ionicons name="pricetag" size={20} color={colors.tint} />
        <View style={styles.appliedText}>
          <Text style={[styles.appliedCode, { color: colors.text, textAlign: 'left' }]}>{coupon.code}</Text>
          <Text style={[styles.saved, { color: colors.tint, textAlign: 'left' }]}>
            {t('couponSaved').replace('{amount}', formatPrice(couponDiscount(coupon, subtotal), t('currency')))}
          </Text>
        </View>
        <Pressable onPress={() => onChange(null)} hitSlop={8} accessibilityLabel={t('removeCoupon')}>
          <Ionicons name="close-circle" size={22} color={colors.muted} />
        </Pressable>
      </View>
    );
  }

  const canApply = code.trim() !== '' && !checking;

  return (
    <View style={styles.box}>
      {firstOrder && (
        <View style={[styles.offer, { backgroundColor: colors.surface }]}>
          <Ionicons name="gift-outline" size={20} color={colors.tint} />
          <Text style={[styles.offerText, { color: colors.text, textAlign: 'left' }]}>
            {t('firstOrderOffer')
              .replace('{code}', firstOrder.code)
              .replace('{percent}', String(firstOrder.value))
              .replace('{max}', formatPrice(firstOrder.maxDiscount ?? 0, t('currency')))
              .replace('{min}', formatPrice(firstOrder.minOrder, t('currency')))}
          </Text>
          <Pressable
            onPress={() => apply(firstOrder.code)}
            disabled={checking}
            hitSlop={6}
            style={[styles.offerButton, { backgroundColor: colors.tint }]}>
            <Text style={styles.applyText}>{t('useFirstOrderCode')}</Text>
          </Pressable>
        </View>
      )}
      <View style={styles.row}>
        <TextInput
          value={code}
          onChangeText={(next) => {
            setCode(next);
            setError('');
          }}
          onSubmitEditing={() => apply()}
          placeholder={t('couponHint')}
          placeholderTextColor={colors.muted}
          autoCapitalize="characters"
          autoCorrect={false}
          returnKeyType="done"
          editable={!checking}
          style={[
            styles.input,
            {
              color: colors.text,
              backgroundColor: colors.surface,
              borderColor: error ? colors.danger : 'transparent',
              textAlign: 'left',
            },
          ]}
        />
        <Pressable
          onPress={() => apply()}
          disabled={!canApply}
          style={[styles.apply, { backgroundColor: canApply || checking ? colors.tint : colors.surface }]}>
          {checking ? (
            <ActivityIndicator color="#FFFFFF" />
          ) : (
            <Text style={[styles.applyText, !canApply && { color: colors.muted }]}>{t('applyCoupon')}</Text>
          )}
        </Pressable>
      </View>
      {error !== '' && <Text style={[styles.error, { color: colors.danger, textAlign: 'left' }]}>{error}</Text>}
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    gap: 8,
  },
  row: {
    flexDirection: 'row',
    gap: 10,
  },
  input: {
    flex: 1,
    borderRadius: 12,
    borderWidth: 1,
    paddingHorizontal: 14,
    paddingVertical: 13,
    fontSize: 16,
  },
  apply: {
    alignItems: 'center',
    justifyContent: 'center',
    minWidth: 88,
    borderRadius: 12,
    paddingHorizontal: 16,
  },
  applyText: {
    color: '#FFFFFF',
    fontSize: 16,
    fontWeight: '700',
  },
  error: {
    fontSize: 14,
  },
  offer: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    borderRadius: 12,
    padding: 12,
  },
  offerText: {
    flex: 1,
    fontSize: 14,
    lineHeight: 20,
  },
  offerButton: {
    borderRadius: 10,
    paddingHorizontal: 14,
    paddingVertical: 8,
  },
  applied: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    borderRadius: 14,
    padding: 14,
  },
  appliedText: {
    flex: 1,
    gap: 2,
  },
  appliedCode: {
    fontSize: 16,
    fontWeight: '700',
    letterSpacing: 0.5,
  },
  saved: {
    fontSize: 14,
    fontWeight: '600',
  },
});