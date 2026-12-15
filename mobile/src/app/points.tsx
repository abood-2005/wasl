import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { FlatList, Pressable, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuth } from '@/auth/auth-context';
import EmptyState from '@/components/empty-state';
import ErrorState from '@/components/error-state';
import { formatDate } from '@/components/order-status';
import { SkeletonBlock } from '@/components/skeleton';
import { fetchPoints, TIER_NAMES, type PointsChange, type PointsInfo, type Tier } from '@/data/points-api';
import { orderKey } from '@/orders/orders-context';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';
import { useGlassTop } from '@/utils/glass-header';

const GUTTER = 16;

// Mooda points: how many the customer has and what they are worth, how they work, and the
// last changes (earned on a rated order, used on an order, given back when one was cancelled).
export default function PointsScreen() {
  const { colors, t } = useSettings();
  const { customer } = useAuth();
  const insets = useSafeAreaInsets();
  const top = useGlassTop();
  const [info, setInfo] = useState<PointsInfo | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!customer) return;
    let current = true;
    setFailed(false);
    fetchPoints(customer.token)
      .then((found) => {
        if (current) setInfo(found);
      })
      .catch(() => {
        if (current) setFailed(true);
      });
    return () => {
      current = false;
    };
  }, [customer, attempt]);

  if (!customer) {
    return (
      <View style={[styles.center, { backgroundColor: colors.background }]}>
        <EmptyState icon="sparkles-outline" title={t('moodaPoints')} hint={t('pointsSignIn')} />
        <Pressable onPress={() => router.push('/sign-in')} style={[styles.signIn, { backgroundColor: colors.tint }]}>
          <Text style={styles.signInText}>{t('signIn')}</Text>
        </Pressable>
      </View>
    );
  }
  if (failed) return <ErrorState fill onRetry={() => setAttempt((n) => n + 1)} />;

  const currency = t('currency');
  return (
    <FlatList
      data={info?.history ?? []}
      keyExtractor={(item, index) => `${item.storeId}-${item.reference}-${item.at}-${index}`}
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={[styles.content, { paddingTop: GUTTER + top, paddingBottom: insets.bottom + 24 }]}
      scrollIndicatorInsets={{ top }}
      ListHeaderComponent={
        info ? (
          <View style={styles.header}>
            <View style={[styles.balance, { backgroundColor: colors.tint }]}>
              <Ionicons name="sparkles" size={26} color="#FFFFFF" />
              <Text style={styles.balanceNumber}>{info.balance.toLocaleString('en-US')}</Text>
              <Text style={styles.balanceLabel}>{t('pointsWorth').replace('{price}', formatPrice(info.valueIqd, currency))}</Text>
            </View>
            <TierCard info={info} />
            <View style={[styles.rules, { backgroundColor: colors.card, borderColor: colors.border }]}>
              <Rule icon="star-outline" text={t('pointsRuleEarn').replace('{n}', String(info.pointsPer1000Iqd))} />
              <Rule
                icon="pricetag-outline"
                text={t('pointsRuleSpend').replace('{price}', formatPrice(info.iqdPerPoint, currency))}
              />
              <Rule icon="pie-chart-outline" text={t('pointsRuleLimit').replace('{n}', String(info.mostDiscountPercent))} />
              <Rule icon="infinite-outline" text={t('pointsRuleNeverExpire')} />
            </View>
            {info.history.length > 0 && (
              <Text style={[styles.heading, { color: colors.text, textAlign: 'left' }]}>{t('pointsHistory')}</Text>
            )}
          </View>
        ) : (
          <View style={styles.header}>
            <SkeletonBlock width="100%" height={150} radius={22} />
            <SkeletonBlock width="100%" height={160} radius={16} />
          </View>
        )
      }
      ItemSeparatorComponent={() => <View style={[styles.line, { backgroundColor: colors.border }]} />}
      renderItem={({ item }) => <ChangeRow change={item} />}
      ListEmptyComponent={
        info ? <EmptyState icon="sparkles-outline" title={t('pointsNoneYet')} hint={t('pointsNoneYetHint')} /> : undefined
      }
    />
  );
}

const TIER_COLORS: Record<Tier, string> = { bronze: '#A0673A', silver: '#8A8F96', gold: '#B8860B' };
const TIERS: Tier[] = ['bronze', 'silver', 'gold'];

// The customer's tier, how far the next one is, and what each tier gets.
function TierCard({ info }: { info: PointsInfo }) {
  const { colors, t } = useSettings();
  const currency = t('currency');
  const tier = info.tier;
  const progress = !tier
    ? t('tierFirst')
    : info.nextTier
      ? (info.ordersToNextTier === 1 ? t('tierNextOne') : t('tierNext'))
          .replace('{n}', String(info.ordersToNextTier))
          .replace('{tier}', t(TIER_NAMES[info.nextTier]))
      : t('tierTop');
  return (
    <View style={[styles.rules, { backgroundColor: colors.card, borderColor: colors.border }]}>
      <View style={styles.rule}>
        <Ionicons name="ribbon" size={26} color={tier ? TIER_COLORS[tier] : colors.muted} />
        <View style={styles.ruleText}>
          <Text style={[styles.tierName, { color: colors.text, textAlign: 'left' }]}>
            {tier ? t('tierMember').replace('{tier}', t(TIER_NAMES[tier])) : t('tierNone')}
          </Text>
          <Text style={[styles.tierHint, { color: colors.muted, textAlign: 'left' }]}>{progress}</Text>
        </View>
      </View>
      {tier === 'gold' && (
        <Text style={[styles.ruleText, { color: colors.tint, textAlign: 'left' }]}>
          {info.goldDeliveryLeft > 0 ? t('tierGoldReady') : t('tierGoldUsed')}
        </Text>
      )}
      {TIERS.map((name) => (
        <View key={name} style={styles.rule}>
          <Ionicons name={name === tier ? 'ribbon' : 'ribbon-outline'} size={20} color={TIER_COLORS[name]} />
          <Text style={[styles.ruleText, { color: colors.text, textAlign: 'left', fontWeight: name === tier ? '700' : '400' }]}>
            {(info.tierOrders[name] === 1 ? t('tierLadderOne') : t('tierLadder'))
              .replace('{tier}', t(TIER_NAMES[name]))
              .replace('{n}', String(info.tierOrders[name]))
              .replace('{price}', formatPrice(info.tierValues[name], currency))}
          </Text>
        </View>
      ))}
      <Text style={[styles.tierHint, { color: colors.muted, textAlign: 'left' }]}>{t('tierGoldPerk')}</Text>
    </View>
  );
}

function Rule({ icon, text }: { icon: 'star-outline' | 'pricetag-outline' | 'pie-chart-outline' | 'infinite-outline'; text: string }) {
  const { colors } = useSettings();
  return (
    <View style={styles.rule}>
      <Ionicons name={icon} size={20} color={colors.tint} />
      <Text style={[styles.ruleText, { color: colors.text, textAlign: 'left' }]}>{text}</Text>
    </View>
  );
}

function ChangeRow({ change }: { change: PointsChange }) {
  const { colors, language, t } = useSettings();
  const label =
    change.kind === 'earned' && change.points < 0
      ? t('pointsTakenBack')
      : change.kind === 'earned'
        ? t('pointsEarned')
        : change.kind === 'returned'
          ? t('pointsReturned')
          : t('pointsUsed');
  const plus = change.points > 0;
  return (
    <Pressable
      onPress={() => router.push({ pathname: '/order/[id]', params: { id: orderKey(change) } })}
      accessibilityRole="button"
      style={styles.change}>
      <View style={styles.changeText}>
        <Text style={[styles.changeLabel, { color: colors.text, textAlign: 'left' }]}>{label}</Text>
        <Text numberOfLines={1} style={[styles.changeWhere, { color: colors.muted, textAlign: 'left' }]}>
          {`${change.storeName} · ${change.reference} · ${formatDate(change.at, language)}`}
        </Text>
      </View>
      <Text style={[styles.changePoints, { color: plus ? colors.tint : colors.text }]}>
        {`\u2066${plus ? '+' : '−'}${Math.abs(change.points).toLocaleString('en-US')}\u2069`}
      </Text>
    </Pressable>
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
  signIn: {
    borderRadius: 999,
    paddingHorizontal: 28,
    paddingVertical: 12,
  },
  signInText: {
    color: '#FFFFFF',
    fontSize: 16,
    fontWeight: '700',
  },
  content: {
    paddingHorizontal: GUTTER,
    flexGrow: 1,
  },
  header: {
    gap: 16,
    marginBottom: 8,
  },
  balance: {
    alignItems: 'center',
    gap: 4,
    borderRadius: 22,
    paddingVertical: 24,
  },
  balanceNumber: {
    color: '#FFFFFF',
    fontSize: 44,
    fontWeight: '800',
  },
  balanceLabel: {
    color: '#FFFFFF',
    fontSize: 15,
    fontWeight: '600',
    opacity: 0.9,
  },
  rules: {
    gap: 14,
    borderRadius: 16,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 16,
  },
  rule: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  ruleText: {
    flex: 1,
    fontSize: 15,
    lineHeight: 21,
  },
  tierName: {
    fontSize: 18,
    fontWeight: '700',
  },
  tierHint: {
    fontSize: 14,
    lineHeight: 20,
  },
  heading: {
    fontSize: 18,
    fontWeight: '700',
    marginTop: 4,
  },
  line: {
    height: StyleSheet.hairlineWidth,
  },
  change: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingVertical: 14,
  },
  changeText: {
    flex: 1,
    gap: 3,
  },
  changeLabel: {
    fontSize: 16,
    fontWeight: '600',
  },
  changeWhere: {
    fontSize: 13,
  },
  changePoints: {
    fontSize: 17,
    fontWeight: '700',
  },
});
