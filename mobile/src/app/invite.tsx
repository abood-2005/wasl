import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { useEffect, useState, type ComponentProps } from 'react';
import { Pressable, ScrollView, Share, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuth } from '@/auth/auth-context';
import EmptyState from '@/components/empty-state';
import ErrorState from '@/components/error-state';
import { formatDate } from '@/components/order-status';
import { SkeletonBlock } from '@/components/skeleton';
import { fetchInvite, type InviteInfo } from '@/data/invite-api';
import { useSettings } from '@/settings/settings-context';
import { formatPrice } from '@/utils/format';
import { useGlassTop } from '@/utils/glass-header';

const GUTTER = 16;

type IconName = ComponentProps<typeof Ionicons>['name'];

// Invite a friend: the customer's one code to share, how it works, where it stands (no friend
// yet, a friend's order on its way, or delivered), and the coupon it earned them.
export default function InviteScreen() {
  const { colors, language, t } = useSettings();
  const { customer } = useAuth();
  const insets = useSafeAreaInsets();
  const top = useGlassTop();
  const [info, setInfo] = useState<InviteInfo | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!customer) return;
    let current = true;
    setFailed(false);
    fetchInvite(customer.token)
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
        <EmptyState icon="gift-outline" title={t('inviteFriend')} hint={t('inviteSignIn')} />
        <Pressable onPress={() => router.push('/sign-in')} style={[styles.button, { backgroundColor: colors.tint }]}>
          <Text style={styles.buttonText}>{t('signIn')}</Text>
        </Pressable>
      </View>
    );
  }
  if (failed) return <ErrorState fill onRetry={() => setAttempt((n) => n + 1)} />;

  const currency = t('currency');
  const amount = info ? formatPrice(info.discountIqd, currency) : '';
  const minimum = info ? formatPrice(info.minOrderIqd, currency) : '';

  const share = () => {
    if (!info) return;
    Share.share({
      message: t('inviteShareMessage').replace('{amount}', amount).replace('{code}', info.code),
    }).catch(() => {});
  };

  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={[styles.content, { paddingTop: GUTTER + top, paddingBottom: insets.bottom + 24 }]}
      scrollIndicatorInsets={{ top }}>
      {info ? (
        <>
          <View style={[styles.hero, { backgroundColor: colors.tint }]}>
            <Ionicons name="gift" size={30} color="#FFFFFF" />
            <Text style={styles.heroTitle}>{t('inviteHeadline').replace('{amount}', amount)}</Text>
            <View style={styles.codeBox}>
              <Text selectable style={styles.code}>
                {info.code}
              </Text>
            </View>
            {info.status === 'open' ? (
              <Pressable
                onPress={share}
                accessibilityRole="button"
                style={({ pressed }) => [styles.shareButton, { opacity: pressed ? 0.8 : 1 }]}>
                <Ionicons name="share-social-outline" size={18} color={colors.tint} />
                <Text style={[styles.shareText, { color: colors.tint }]}>{t('inviteShare')}</Text>
              </Pressable>
            ) : null}
          </View>

          <View style={[styles.card, { backgroundColor: colors.card, borderColor: colors.border }]}>
            <Rule icon="person-add-outline" text={t('inviteRuleFriend').replace('{amount}', amount).replace('{minimum}', minimum)} />
            <Rule icon="gift-outline" text={t('inviteRuleYou').replace('{amount}', amount).replace('{days}', String(info.rewardDays))} />
            <Rule icon="lock-closed-outline" text={t('inviteRuleOnce')} />
          </View>

          <View style={[styles.card, { backgroundColor: colors.card, borderColor: colors.border }]}>
            <Text style={[styles.heading, { color: colors.text, textAlign: 'left' }]}>{t('inviteStatus')}</Text>
            <Text style={[styles.body, { color: colors.muted, textAlign: 'left' }]}>
              {info.status === 'open'
                ? t('inviteStatusOpen')
                : info.status === 'waiting'
                  ? t('inviteStatusWaiting')
                  : t('inviteStatusRewarded')}
            </Text>
            {info.reward ? (
              <View style={[styles.reward, { backgroundColor: colors.surface }]}>
                <Text style={[styles.rewardTitle, { color: colors.text, textAlign: 'left' }]}>
                  {t('inviteRewardTitle').replace('{amount}', formatPrice(info.reward.discountIqd, currency))}
                </Text>
                <Text selectable style={[styles.rewardCode, { color: colors.tint, textAlign: 'left' }]}>
                  {info.reward.code}
                </Text>
                <Text style={[styles.body, { color: colors.muted, textAlign: 'left' }]}>
                  {info.reward.used
                    ? t('inviteRewardUsed')
                    : info.reward.expired
                      ? t('inviteRewardExpired')
                      : t('inviteRewardUse')
                          .replace('{minimum}', formatPrice(info.reward.minOrderIqd, currency))
                          .replace('{date}', info.reward.endsAt ? formatDate(info.reward.endsAt, language) : '')}
                </Text>
              </View>
            ) : null}
          </View>
        </>
      ) : (
        <>
          <SkeletonBlock width="100%" height={210} radius={22} />
          <SkeletonBlock width="100%" height={150} radius={16} />
          <SkeletonBlock width="100%" height={90} radius={16} />
        </>
      )}
    </ScrollView>
  );
}

function Rule({ icon, text }: { icon: IconName; text: string }) {
  const { colors } = useSettings();
  return (
    <View style={styles.rule}>
      <Ionicons name={icon} size={20} color={colors.tint} />
      <Text style={[styles.ruleText, { color: colors.text, textAlign: 'left' }]}>{text}</Text>
    </View>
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
  button: {
    borderRadius: 999,
    paddingHorizontal: 28,
    paddingVertical: 12,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 16,
    fontWeight: '700',
  },
  content: {
    paddingHorizontal: GUTTER,
    gap: 16,
    flexGrow: 1,
  },
  hero: {
    alignItems: 'center',
    gap: 12,
    borderRadius: 22,
    paddingVertical: 24,
    paddingHorizontal: 20,
  },
  heroTitle: {
    color: '#FFFFFF',
    fontSize: 20,
    fontWeight: '800',
    textAlign: 'center',
  },
  codeBox: {
    borderRadius: 14,
    borderWidth: 2,
    borderStyle: 'dashed',
    borderColor: 'rgba(255,255,255,0.8)',
    paddingHorizontal: 22,
    paddingVertical: 10,
  },
  code: {
    color: '#FFFFFF',
    fontSize: 26,
    fontWeight: '800',
    letterSpacing: 2,
  },
  shareButton: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    borderRadius: 999,
    backgroundColor: '#FFFFFF',
    paddingHorizontal: 22,
    paddingVertical: 11,
  },
  shareText: {
    fontSize: 16,
    fontWeight: '700',
  },
  card: {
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
  heading: {
    fontSize: 18,
    fontWeight: '700',
  },
  body: {
    fontSize: 15,
    lineHeight: 21,
  },
  reward: {
    gap: 6,
    borderRadius: 12,
    padding: 14,
  },
  rewardTitle: {
    fontSize: 16,
    fontWeight: '700',
  },
  rewardCode: {
    fontSize: 22,
    fontWeight: '800',
    letterSpacing: 1.5,
  },
});
