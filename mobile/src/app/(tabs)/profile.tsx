import Ionicons from '@expo/vector-icons/Ionicons';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useState, type ComponentProps } from 'react';
import { Alert, Linking, Pressable, ScrollView, StyleSheet,  Switch, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuth } from '@/auth/auth-context';
import { useAddresses } from '@/checkout/addresses-context';
import ChoiceRow from '@/components/choice-row';
import HoldToConfirm from '@/components/hold-to-confirm';
import UndoNotice from '@/components/undo-notice';
import { apiGet } from '@/data/api-client';
import { useTabBarSpace } from '@/components/floating-tab-bar';
import { openLegalPage } from '@/constants/legal';
import { fetchPoints, TIER_NAMES, type Tier } from '@/data/points-api';
import { isSampleFailing, setSampleFailure } from '@/data/sample-network';
import type { Language } from '@/i18n/strings';
import { useOrders } from '@/orders/orders-context';
import { useAiPermission } from '@/settings/ai-permission';
import { useSettings, type ThemeChoice } from '@/settings/settings-context';
import { displayPhone } from '@/utils/phone';


type IconName = ComponentProps<typeof Ionicons>['name'];

// A row that opens another page, with an icon, a label and an optional count.
function LinkRow({ icon, label, count, onPress }: { icon: IconName; label: string; count?: number; onPress: () => void }) {
  const { colors, isRTL } = useSettings();
  return (
    <Pressable onPress={onPress} style={styles.linkRow}>
      <View style={[styles.linkIcon, { backgroundColor: colors.surface }]}>
        <Ionicons name={icon} size={20} color={colors.text} />
      </View>
      <Text style={[styles.linkLabel, { color: colors.text, textAlign: 'left' }]}>{label}</Text>
      {count !== undefined && count > 0 && <Text style={[styles.count, { color: colors.muted }]}>{count}</Text>}
      <Ionicons name={isRTL ? 'chevron-back' : 'chevron-forward'} size={20} color={colors.muted} />
    </Pressable>
  );
}

export default function ProfileScreen() {
  const { theme, language, isRTL, colors, t, setTheme, setLanguage } = useSettings();
  const { customer, signOut, updateName, deleteMyAccount } = useAuth();
  // The name being typed while editing it, or null when not editing.
  const [nameDraft, setNameDraft] = useState<string | null>(null);
  const [sampleFailing, setSampleFailing] = useState(isSampleFailing);
  // Held to delete the account: a few seconds to undo before it is really deleted.
  const [deletingAccount, setDeletingAccount] = useState(false);
  // Mooda's WhatsApp number (the Railway setting SUPPORT_WHATSAPP); no row without it.
  const [supportWhatsApp, setSupportWhatsApp] = useState<string | null>(null);
  useEffect(() => {
    apiGet<{ whatsapp: string | null }>('/api/contact')
      .then((contact) => setSupportWhatsApp(contact?.whatsapp ?? null))
      .catch(() => {});
  }, []);
  // The Mooda points balance, read again each time the tab shows.
  const [pointsBalance, setPointsBalance] = useState<number | undefined>(undefined);
  const [tier, setTier] = useState<Tier | null>(null);
  useFocusEffect(
    useCallback(() => {
      if (!customer) return;
      let current = true;
      fetchPoints(customer.token)
        .then((info) => {
          if (!current) return;
          setPointsBalance(info.balance);
          setTier(info.tier);
        })
        .catch(() => {});
      return () => {
        current = false;
      };
    }, [customer]),
  );
  const aiPermission = useAiPermission(customer?.phone);
  const { orders } = useOrders();
  const { addresses } = useAddresses();
  const insets = useSafeAreaInsets();
  const tabBarSpace = useTabBarSpace();
  const textAlign = 'left';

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

  function confirmSignOut() {
    Alert.alert(t('signOutQuestion'), undefined, [
      { text: t('cancel'), style: 'cancel' },
      { text: t('signOut'), style: 'destructive', onPress: signOut },
    ]);
  }

  // Turned off: the assistant and search by photo ask again before they send anything.
  function askToTurnOffAi() {
    Alert.alert(t('aiPermissionOffQuestion'), t('aiPermissionOffHint'), [
      { text: t('cancel'), style: 'cancel' },
      { text: t('aiPermissionTurnOff'), style: 'destructive', onPress: () => aiPermission.setAllowed(false) },
    ]);
  }

  // The app stores require a way to delete the account from inside the app. It is held to
  // confirm, then only deleted when the Undo time runs out.
  function deleteAccountNow() {
    setDeletingAccount(false);
    deleteMyAccount().catch(() => Alert.alert(t('errorTitle'), t('deleteAccountFailed')));
  }

  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={[styles.content, { paddingTop: insets.top + 12, paddingBottom: tabBarSpace }]}>
      <Text style={[styles.title, { color: colors.text, textAlign }]}>{t('tabProfile')}</Text>

      <View style={[cardStyle, styles.account]}>
        <View style={[styles.avatar, { backgroundColor: customer ? colors.tint : colors.surface }]}>
          {customer ? (
            <Text style={styles.initial}>{customer.name.trim().charAt(0).toUpperCase()}</Text>
          ) : (
            <Ionicons name="person" size={30} color={colors.muted} />
          )}
        </View>
        <View style={styles.accountText}>
          {nameDraft !== null ? (
            <TextInput
              value={nameDraft}
              onChangeText={setNameDraft}
              autoFocus
              maxLength={60}
              placeholder={t('namePlaceholder')}
              placeholderTextColor={colors.muted}
              style={[styles.nameInput, { color: colors.text, borderColor: colors.tint, textAlign }]}
            />
          ) : (
            <Text numberOfLines={1} style={[styles.accountName, { color: colors.text, textAlign }]}>
              {customer ? customer.name : t('guest')}
            </Text>
          )}
          <Text style={[styles.accountHint, { color: colors.muted, textAlign }]}>
            {/* The phone number reads left to right, also in Arabic. */}
            {customer ? `\u2066${displayPhone(customer.phone)}\u2069` : t('guestHint')}
          </Text>
        </View>
        {customer && nameDraft === null && (
          <Pressable
            onPress={() => setNameDraft(customer.name)}
            hitSlop={8}
            accessibilityLabel={t('editName')}
            style={[styles.editButton, { backgroundColor: colors.surface }]}>
            <Ionicons name="pencil" size={18} color={colors.text} />
          </Pressable>
        )}
      </View>
      {nameDraft !== null && (
        <View style={styles.nameActions}>
          <Pressable onPress={() => setNameDraft(null)} style={[styles.nameButton, { borderColor: colors.border }]}>
            <Text style={[styles.nameButtonText, { color: colors.text }]}>{t('cancel')}</Text>
          </Pressable>
          <Pressable
            onPress={() => {
              updateName(nameDraft.trim())
                .then(() => setNameDraft(null))
                .catch(() => Alert.alert(t('errorTitle'), t('nameSaveFailed')));
            }}
            disabled={nameDraft.trim().length < 2}
            style={[
              styles.nameButton,
              { backgroundColor: nameDraft.trim().length >= 2 ? colors.tint : colors.surface, borderColor: 'transparent' },
            ]}>
            <Text style={[styles.nameButtonText, { color: nameDraft.trim().length >= 2 ? '#FFFFFF' : colors.muted }]}>
              {t('save')}
            </Text>
          </Pressable>
        </View>
      )}
      {!customer && (
        <Pressable onPress={() => router.push('/sign-in')} style={[styles.signIn, { backgroundColor: colors.tint }]}>
          <Text style={styles.signInText}>{t('signIn')}</Text>
        </Pressable>
      )}

      <View style={cardStyle}>
        <LinkRow icon="receipt-outline" label={t('myOrders')} count={orders.length} onPress={() => router.push('/orders')} />
        <View style={[styles.divider, { backgroundColor: colors.border }]} />
        <LinkRow
          icon="location-outline"
          label={t('savedAddresses')}
          count={addresses.length}
          onPress={() => router.push('/addresses')}
        />
        {customer && (
          <>
            <View style={[styles.divider, { backgroundColor: colors.border }]} />
            <LinkRow
              icon="sparkles-outline"
              label={tier ? `${t('moodaPoints')} · ${t(TIER_NAMES[tier])}` : t('moodaPoints')}
              count={pointsBalance}
              onPress={() => router.push('/points')}
            />
            <View style={[styles.divider, { backgroundColor: colors.border }]} />
            <LinkRow icon="gift-outline" label={t('inviteFriend')} onPress={() => router.push('/invite')} />
          </>
        )}
      </View>

      <View style={cardStyle}>
        <Text style={[styles.heading, { color: colors.text, textAlign }]}>{t('appearance')}</Text>
        <ChoiceRow options={themeOptions} selected={theme} onSelect={setTheme} />
        <Text style={[styles.heading, { color: colors.text, textAlign }]}>{t('language')}</Text>
        <ChoiceRow options={languageOptions} selected={language} onSelect={setLanguage} />
      </View>

      <View style={cardStyle}>
        {supportWhatsApp && (
          <>
            <LinkRow
              icon="logo-whatsapp"
              label={t('contactWhatsApp')}
              onPress={() =>
                Linking.openURL(
                  `https://wa.me/${supportWhatsApp}?text=${encodeURIComponent(t('contactWhatsAppMessage'))}`,
                ).catch(() => {})
              }
            />
            <View style={[styles.divider, { backgroundColor: colors.border }]} />
          </>
        )}
        <LinkRow icon="help-circle-outline" label={t('helpFaq')} onPress={() => router.push('/faq')} />
        <View style={[styles.divider, { backgroundColor: colors.border }]} />
        {aiPermission.allowed && (
          <>
            <LinkRow icon="sparkles-outline" label={t('aiPermissionRow')} onPress={askToTurnOffAi} />
            <View style={[styles.divider, { backgroundColor: colors.border }]} />
          </>
        )}
        <LinkRow
          icon="shield-checkmark-outline"
          label={t('privacyPolicy')}
          onPress={() => openLegalPage('privacy', language)}
        />
        <View style={[styles.divider, { backgroundColor: colors.border }]} />
        <LinkRow
          icon="document-text-outline"
          label={t('termsOfUse')}
          onPress={() => openLegalPage('terms', language)}
        />
      </View>

      {/* Development only: makes every sample request fail, to try the "Try again" screens. */}
      {__DEV__ && (
        <View style={[cardStyle, styles.sampleRow]}>
          <Text style={[styles.sampleText, { color: colors.muted, textAlign }]}>{t('sampleFail')}</Text>
          <Switch
            value={sampleFailing}
            onValueChange={(on) => {
              setSampleFailure(on);
              setSampleFailing(on);
            }}
            trackColor={{ true: colors.danger }}
          />
        </View>
      )}


      {customer && (
        <Pressable onPress={confirmSignOut} style={[styles.signOut, { borderColor: colors.danger }]}>
          <Ionicons name="log-out-outline" size={20} color={colors.danger} />
          <Text style={[styles.signOutText, { color: colors.danger }]}>{t('signOut')}</Text>
        </Pressable>
      )}
      {customer &&
        (deletingAccount ? (
          <UndoNotice
            message={t('accountDeleting')}
            onUndo={() => setDeletingAccount(false)}
            onExpire={deleteAccountNow}
          />
        ) : (
          <View style={styles.deleteAccount}>
            <Text style={[styles.deleteAccountText, { color: colors.muted }]}>{t('deleteAccountHint')}</Text>
            <HoldToConfirm label={t('holdToDeleteAccount')} onConfirm={() => setDeletingAccount(true)} />
          </View>
        ))}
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
  initial: {
    color: '#FFFFFF',
    fontSize: 26,
    fontWeight: '800',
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
  editButton: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 38,
    height: 38,
    borderRadius: 19,
  },
  nameInput: {
    fontSize: 18,
    fontWeight: '700',
    borderBottomWidth: 2,
    paddingVertical: 4,
  },
  nameActions: {
    flexDirection: 'row',
    gap: 10,
  },
  nameButton: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    height: 46,
    borderWidth: 1,
    borderRadius: 23,
  },
  nameButtonText: {
    fontSize: 16,
    fontWeight: '700',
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
  sampleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  sampleText: {
    flex: 1,
    fontSize: 14,
    fontStyle: 'italic',
  },
  signOut: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    height: 52,
    borderWidth: 1.5,
    borderRadius: 26,
  },
  signOutText: {
    fontSize: 16,
    fontWeight: '700',
  },
  deleteAccount: {
    gap: 10,
    marginTop: 8,
  },
  deleteAccountText: {
    fontSize: 13,
    textAlign: 'center',
  },
});