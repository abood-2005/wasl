import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { Alert, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuth } from '@/auth/auth-context';
import ErrorState from '@/components/error-state';
import { SkeletonBlock } from '@/components/skeleton';
import { fetchExchangeOptions, type ExchangeOptions } from '@/data/orders-api';
import { choiceLabel } from '@/orders/exchange-text';
import { orderProblem } from '@/orders/order-problems';
import { orderKey, useOrders } from '@/orders/orders-context';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';
import { useGlassTop } from '@/utils/glass-header';

const GUTTER = 16;

// What the customer chose for one line: the new size and colour, and how many pieces.
type Choice = { size: string | null; color: string | null; quantity: number };

// Ask to exchange a size or colour (backend/order_exchanges.py): for each product of the
// delivered order, the sizes and colours in stock now; the customer picks the new one (and how
// many, when they bought more than one), may add a note, and sends it to the store.
export default function ExchangeScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { colors, t } = useSettings();
  const { customer } = useAuth();
  const { orders, requestExchange } = useOrders();
  const insets = useSafeAreaInsets();
  const top = useGlassTop();
  const order = orders.find((item) => orderKey(item) === id);
  const [options, setOptions] = useState<ExchangeOptions | null>(null);
  const [failed, setFailed] = useState<unknown>(null);
  const [attempt, setAttempt] = useState(0);
  const [chosen, setChosen] = useState<Record<number, Choice>>({});
  const [note, setNote] = useState('');
  const [sending, setSending] = useState(false);

  useEffect(() => {
    if (!customer || !order) return;
    let current = true;
    setFailed(null);
    fetchExchangeOptions(customer.token, order)
      .then((found) => {
        if (current) setOptions(found);
      })
      .catch((error) => {
        if (current) setFailed(error ?? true);
      });
    return () => {
      current = false;
    };
    // The order object changes when the list reloads; its key is what matters.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [customer, id, attempt]);

  if (!order || !customer) return <ErrorState fill onRetry={() => router.back()} />;
  if (failed) {
    return (
      <View style={[styles.center, { backgroundColor: colors.background }]}>
        <Text style={[styles.hint, { color: colors.text, textAlign: 'center' }]}>{orderProblem(failed, t)}</Text>
        <Pressable onPress={() => setAttempt((n) => n + 1)} style={[styles.send, { backgroundColor: colors.tint }]}>
          <Text style={styles.sendText}>{t('tryAgain')}</Text>
        </Pressable>
      </View>
    );
  }

  const currency = t('currency');
  const picked = Object.entries(chosen).map(([line, choice]) => ({ line: Number(line), ...choice }));

  const pick = (line: number, size: string | null, color: string | null, most: number) => {
    setChosen((current) => {
      const now = current[line];
      if (now && now.size === size && now.color === color) {
        const { [line]: _removed, ...rest } = current;
        return rest;
      }
      return { ...current, [line]: { size, color, quantity: now?.quantity ?? most } };
    });
  };

  const count = (line: number, change: number, most: number) => {
    setChosen((current) => {
      const now = current[line];
      if (!now) return current;
      return { ...current, [line]: { ...now, quantity: Math.min(most, Math.max(1, now.quantity + change)) } };
    });
  };

  const send = () => {
    setSending(true);
    requestExchange(orderKey(order), { items: picked, note: note.trim() })
      .then(() => router.back())
      .catch((error) => Alert.alert(t('errorTitle'), orderProblem(error, t, (productId) => order.lines.find((line) => line.productId === productId)?.name ?? '')))
      .finally(() => setSending(false));
  };

  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={[styles.content, { paddingTop: GUTTER + top, paddingBottom: insets.bottom + 32 }]}
      scrollIndicatorInsets={{ top }}
      keyboardShouldPersistTaps="handled">
      <Text style={[styles.hint, { color: colors.muted, textAlign: 'left' }]}>{t('exchangeChooseHint')}</Text>

      {options ? (
        options.lines.map((line) => {
          const choice = chosen[line.line];
          return (
            <View key={line.line} style={[styles.card, { backgroundColor: colors.card, borderColor: colors.border }]}>
              <View style={styles.lineRow}>
                <Image source={line.photoUrl} style={[styles.photo, { backgroundColor: colors.surface }]} />
                <View style={styles.lineText}>
                  <Text numberOfLines={2} style={[styles.name, { color: colors.text, textAlign: 'left' }]}>
                    {line.name}
                  </Text>
                  <Text style={[styles.detail, { color: colors.muted, textAlign: 'left' }]}>
                    {`${t('exchangeNow').replace('{choice}', choiceLabel(line.size, line.color, t))} · ×${line.quantity}`}
                  </Text>
                </View>
              </View>
              {line.options.length === 0 ? (
                <Text style={[styles.detail, { color: colors.muted, textAlign: 'left' }]}>{t('exchangeNoOptions')}</Text>
              ) : (
                <View style={styles.chips}>
                  {line.options.map((option) => {
                    const on = choice?.size === option.size && choice?.color === option.color;
                    return (
                      <Pressable
                        key={`${option.color ?? ''}-${option.size ?? ''}`}
                        onPress={() => pick(line.line, option.size, option.color, line.quantity)}
                        accessibilityRole="button"
                        accessibilityState={{ selected: on }}
                        style={[
                          styles.chip,
                          { borderColor: on ? colors.tint : colors.border, backgroundColor: on ? colors.tint : colors.card },
                        ]}>
                        <Text style={[styles.chipText, { color: on ? '#FFFFFF' : colors.text }]}>
                          {choiceLabel(option.size, option.color, t)}
                        </Text>
                      </Pressable>
                    );
                  })}
                </View>
              )}
              {choice && line.quantity > 1 && (
                <View style={styles.countRow}>
                  <Text style={[styles.detail, { color: colors.text }]}>{t('exchangeHowMany')}</Text>
                  <View style={styles.stepper}>
                    <Pressable onPress={() => count(line.line, -1, line.quantity)} hitSlop={8} accessibilityRole="button">
                      <Ionicons name="remove-circle-outline" size={28} color={colors.tint} />
                    </Pressable>
                    <Text style={[styles.countText, { color: colors.text }]}>{choice.quantity}</Text>
                    <Pressable onPress={() => count(line.line, 1, line.quantity)} hitSlop={8} accessibilityRole="button">
                      <Ionicons name="add-circle-outline" size={28} color={colors.tint} />
                    </Pressable>
                  </View>
                </View>
              )}
            </View>
          );
        })
      ) : (
        <>
          <SkeletonBlock width="100%" height={150} radius={16} />
          <SkeletonBlock width="100%" height={150} radius={16} />
        </>
      )}

      <TextInput
        value={note}
        onChangeText={setNote}
        placeholder={t('exchangeNote')}
        placeholderTextColor={colors.muted}
        maxLength={300}
        multiline
        style={[styles.note, { color: colors.text, borderColor: colors.border, backgroundColor: colors.card, textAlign: 'left' }]}
      />

      {options && (
        <View style={[styles.fee, { backgroundColor: colors.surface }]}>
          <Ionicons name="bicycle-outline" size={20} color={colors.tint} />
          <Text style={[styles.feeText, { color: colors.text, textAlign: 'left' }]}>
            {t('exchangeFeeNote').replace('{price}', formatPrice(options.deliveryFeeIqd, currency))}
          </Text>
        </View>
      )}

      <Pressable
        onPress={send}
        disabled={picked.length === 0 || sending}
        accessibilityRole="button"
        style={[styles.send, { backgroundColor: colors.tint }, (picked.length === 0 || sending) && { opacity: 0.5 }]}>
        <Text style={styles.sendText}>{t('exchangeSend')}</Text>
      </Pressable>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  center: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 16,
    padding: 24,
  },
  content: {
    paddingHorizontal: GUTTER,
    gap: 14,
  },
  hint: {
    fontSize: 15,
    lineHeight: 21,
  },
  card: {
    gap: 12,
    borderRadius: 16,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 14,
  },
  lineRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  photo: {
    width: 56,
    height: 56,
    borderRadius: 12,
  },
  lineText: {
    flex: 1,
    gap: 3,
  },
  name: {
    fontSize: 16,
    fontWeight: '700',
  },
  detail: {
    fontSize: 14,
  },
  chips: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
  },
  chip: {
    borderWidth: 1.5,
    borderRadius: 999,
    paddingHorizontal: 14,
    paddingVertical: 8,
  },
  chipText: {
    fontSize: 14,
    fontWeight: '600',
  },
  countRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  stepper: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
  },
  countText: {
    fontSize: 17,
    fontWeight: '700',
    minWidth: 20,
    textAlign: 'center',
  },
  note: {
    minHeight: 80,
    borderWidth: 1,
    borderRadius: 14,
    padding: 12,
    fontSize: 15,
    textAlignVertical: 'top',
  },
  fee: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    borderRadius: 14,
    padding: 12,
  },
  feeText: {
    flex: 1,
    fontSize: 14,
    fontWeight: '600',
  },
  send: {
    height: 52,
    borderRadius: 26,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 28,
  },
  sendText: {
    color: '#FFFFFF',
    fontSize: 16,
    fontWeight: '700',
  },
});
