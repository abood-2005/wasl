import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import type { ComponentProps } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAddresses } from '@/checkout/addresses-context';
import ChoiceRow from '@/components/choice-row';
import { useTabBarSpace } from '@/components/floating-tab-bar';
import type { Language } from '@/i18n/strings';
import { useOrders } from '@/orders/orders-context';
import { useSettings, type ThemeChoice } from '@/settings/settings-context';

type IconName = ComponentProps<typeof Ionicons>['name'];

// A row that opens another page, with an icon, a label and an optional count.
function LinkRow({ icon, label, count, onPress }: { icon: IconName; label: string; count?: number; onPress: () => void }) {
  const { colors, isRTL } = useSettings();
  return (
    <Pressable onPress={onPress} style={styles.linkRow}>
      <View style={[styles.linkIcon, { backgroundColor: colors.surface }]}>
        <Ionicons name={icon} size={20} color={colors.text} />
      </View>
      <Text style={[styles.linkLabel, { color: colors.text, textAlign: isRTL ? 'right' : 'left' }]}>{label}</Text>
      {count !== undefined && count > 0 && <Text style={[styles.count, { color: colors.muted }]}>{count}</Text>}
      <Ionicons name={isRTL ? 'chevron-back' : 'chevron-forward'} size={20} color={colors.muted} />
    </Pressable>
  );
}

export default function ProfileScreen() {
  const { theme, language, isRTL, colors, t, setTheme, setLanguage } = useSettings();
  const { orders } = useOrders();
  const { addresses } = useAddresses();
  const insets = useSafeAreaInsets();
  const tabBarSpace = useTabBarSpace();
  const textAlign = isRTL ? 'right' : 'left';

  const themeOptions: { value: ThemeChoice; label: string }[] = [
    { value: 'system', label: t('themeSystem') },
    { value: 'light', label: t('themeLight') },
    { value: 'dark', label: t('themeDark') },
  ];
  const languageOptions: { value: Language; label: string }[] = [
    { value: 'en', label: 'English' },
    { value: 'ar', label: 'العربية' },
  ];
  const cardStyle = [styles.card, { backgroundColor: colors.card, borderColor: colors.border }];

  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={[styles.content, { paddingTop: insets.top + 12, paddingBottom: tabBarSpace }]}>
      <Text style={[styles.title, { color: colors.text, textAlign }]}>{t('tabProfile')}</Text>

      {/* Until sign-in is built, everyone is a guest; the name and phone go here afterwards. */}
      <View style={[cardStyle, styles.account]}>
        <View style={[styles.avatar, { backgroundColor: colors.surface }]}>
          <Ionicons name="person" size={30} color={colors.muted} />
        </View>
        <View style={styles.accountText}>
          <Text style={[styles.accountName, { color: colors.text, textAlign }]}>{t('guest')}</Text>
          <Text style={[styles.accountHint, { color: colors.muted, textAlign }]}>{t('guestHint')}</Text>
        </View>
      </View>
      <Pressable onPress={() => router.push('/sign-in')} style={[styles.signIn, { backgroundColor: colors.tint }]}>
        <Text style={styles.signInText}>{t('signIn')}</Text>
      </Pressable>

      <View style={cardStyle}>
        <LinkRow icon="receipt-outline" label={t('myOrders')} count={orders.length} onPress={() => router.push('/orders')} />
        <View style={[styles.divider, { backgroundColor: colors.border }]} />
        <View style={styles.linkRow}>
          <View style={[styles.linkIcon, { backgroundColor: colors.surface }]}>
            <Ionicons name="location-outline" size={20} color={colors.text} />
          </View>
          <Text style={[styles.linkLabel, { color: colors.text, textAlign }]}>{t('savedAddresses')}</Text>
          <Text style={[styles.count, { color: colors.muted }]}>{addresses.length}</Text>
        </View>
      </View>

      <View style={cardStyle}>
        <Text style={[styles.heading, { color: colors.text, textAlign }]}>{t('appearance')}</Text>
        <ChoiceRow options={themeOptions} selected={theme} onSelect={setTheme} />
        <Text style={[styles.heading, { color: colors.text, textAlign }]}>{t('language')}</Text>
        <ChoiceRow options={languageOptions} selected={language} onSelect={setLanguage} />
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  content: {
    gap: 14,
    paddingHorizontal: 16,
  },
  title: {
    fontSize: 32,
    fontWeight: '800',
  },
  card: {
    gap: 12,
    borderRadius: 22,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 16,
  },
  account: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
  },
  avatar: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 60,
    height: 60,
    borderRadius: 30,
  },
  accountText: {
    flex: 1,
    gap: 3,
  },
  accountName: {
    fontSize: 20,
    fontWeight: '700',
  },
  accountHint: {
    fontSize: 14,
  },
  signIn: {
    alignItems: 'center',
    justifyContent: 'center',
    height: 52,
    borderRadius: 26,
  },
  signInText: {
    color: '#FFFFFF',
    fontSize: 17,
    fontWeight: '700',
  },
  linkRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  linkIcon: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 38,
    height: 38,
    borderRadius: 19,
  },
  linkLabel: {
    flex: 1,
    fontSize: 16,
    fontWeight: '600',
  },
  count: {
    fontSize: 15,
  },
  divider: {
    height: StyleSheet.hairlineWidth,
  },
  heading: {
    fontSize: 16,
    fontWeight: '700',
  },
});