import Ionicons from '@expo/vector-icons/Ionicons';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuth } from '@/auth/auth-context';
import { track } from '@/analytics/analytics';
import { BotCheck, type CheckState } from '@/components/bot-check';
import { ApiError } from '@/data/api-client';
import { requestCode, saveName, verifyCode, type Channel, type Customer } from '@/data/auth-api';
import type { StringKey } from '@/i18n/strings';
import { useSettings } from '@/settings/settings-context';
import { toWesternDigits } from '@/utils/format';
import { useGlassTop } from '@/utils/glass-header';
import { displayPhone, fullPhone, groupLocal, isValidLocal, localDigits } from '@/utils/phone';

type Step = 'phone' | 'code' | 'name';

const CODE_LENGTH = 6;

// What to tell the customer when the server couldn't send or check a code.
function problem(error: unknown): StringKey {
  // The Turnstile check didn't pass (403), or this build is too old to make it (426).
  if (error instanceof ApiError && (error.code === 'bot_check_failed' || error.status === 426)) {
    return 'botCheckFailed';
  }
  if (error instanceof ApiError && error.status === 429) return 'tooManyCodes';
  if (error instanceof ApiError && error.status === 503) return 'signInUnavailable';
  // Blocked on the admin site.
  if (error instanceof ApiError && error.status === 403) return 'numberBlocked';
  return 'signInFailed';
}

export default function SignInScreen() {
  // Set when the customer came from "Continue to checkout", so they go back there afterwards.
  const { storeId } = useLocalSearchParams<{ storeId?: string }>();
  const { colors, isRTL, t } = useSettings();
  const { signIn } = useAuth();
  const insets = useSafeAreaInsets();
  const top = useGlassTop();
  const textAlign = 'left';

  const [step, setStep] = useState<Step>('phone');
  const [digits, setDigits] = useState('');
  const [channel, setChannel] = useState<Channel>('whatsapp');
  const [code, setCode] = useState('');
  const [token, setToken] = useState('');
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [secondsLeft, setSecondsLeft] = useState(0);
  // The Turnstile check (components/bot-check.tsx); a new round after every code request.
  const [check, setCheck] = useState<CheckState>({ status: 'waiting' });
  const [checkRound, setCheckRound] = useState(0);

  // Counts down to when "Resend" can be used.
  useEffect(() => {
    if (secondsLeft <= 0) return;
    const timer = setTimeout(() => setSecondsLeft((s) => s - 1), 1000);
    return () => clearTimeout(timer);
  }, [secondsLeft]);

  const phone = fullPhone(digits);

  function finish(session: Customer & { token: string }, isNewCustomer: boolean) {
    signIn(session);
    track('sign_in_completed', { is_new_customer: isNewCustomer, return_to_checkout: Boolean(storeId) });
    if (storeId) {
      router.replace({ pathname: '/checkout', params: { storeId } });
    } else {
      router.back();
    }
  }

  async function sendCode(how: Channel) {
    setBusy(true);
    setError('');
    try {
      // The server says how long until another code can be asked for.
      const wait = await requestCode(phone, how, check.status === 'ready' ? check.token : null);
      setChannel(how);
      setCode('');
      setSecondsLeft(wait);
      setStep('code');
    } catch (failure) {
      setError(t(problem(failure)));
    }
    // A check's token works once: a new check for the next request.
    setCheck({ status: 'waiting' });
    setCheckRound((round) => round + 1);
    setBusy(false);
  }

  async function checkCode(entered: string) {
    setBusy(true);
    setError('');
    let result: Awaited<ReturnType<typeof verifyCode>>;
    try {
      result = await verifyCode(phone, entered);
    } catch (failure) {
      setBusy(false);
      setError(t(problem(failure)));
      setCode('');
      return;
    }
    setBusy(false);
    if (!result.ok) {
      setError(t('wrongCode'));
      setCode('');
      return;
    }
    if (result.customer) {
      finish({ ...result.customer, token: result.token }, false);
    } else {
      setToken(result.token);
      setStep('name');
    }
  }

  function onCodeChange(text: string) {
    const entered = toWesternDigits(text).replace(/\D/g, '').slice(0, CODE_LENGTH);
    setCode(entered);
    if (entered.length === CODE_LENGTH) {
      checkCode(entered);
    }
  }

  async function submitName() {
    setBusy(true);
    setError('');
    try {
      const customer = await saveName(token, name.trim());
      finish({ id: customer.id, phone, name: customer.name, token }, true);
    } catch {
      setError(t('nameSaveFailed'));
    }
    setBusy(false);
  }

  const button = (label: string, onPress: () => void, enabled: boolean) => (
    <Pressable
      onPress={onPress}
      disabled={!enabled || busy}
      style={[styles.button, { backgroundColor: enabled ? colors.tint : colors.surface }]}>
      {busy ? (
        <ActivityIndicator color="#FFFFFF" />
      ) : (
        <Text style={[styles.buttonText, !enabled && { color: colors.muted }]}>{label}</Text>
      )}
    </Pressable>
  );

  return (
    <KeyboardAvoidingView
      style={[styles.screen, { backgroundColor: colors.background }]}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView
        contentContainerStyle={[styles.content, { paddingTop: 24 + top, paddingBottom: insets.bottom + 24 }]}
        scrollIndicatorInsets={{ top }}
        keyboardShouldPersistTaps="handled">
        <View style={[styles.icon, { backgroundColor: colors.tint }]}>
          <Ionicons
            name={step === 'phone' ? 'phone-portrait-outline' : step === 'code' ? 'chatbubble-ellipses-outline' : 'person-outline'}
            size={30}
            color="#FFFFFF"
          />
        </View>

        {step === 'phone' && (
          <>
            <Text style={[styles.title, { color: colors.text, textAlign }]}>{t('signIn')}</Text>
            <Text style={[styles.hint, { color: colors.muted, textAlign }]}>{t('phoneHint')}</Text>

            {/* Phone numbers always read left to right, also in Arabic. */}
            <View style={[styles.phoneBox, { backgroundColor: colors.card, borderColor: colors.border }]}>
              <Text style={[styles.prefix, { color: colors.text, borderColor: colors.border }]}>🇮🇶 +964</Text>
              <TextInput
                value={groupLocal(digits)}
                onChangeText={(text) => setDigits(localDigits(text))}
                placeholder="770 123 4567"
                placeholderTextColor={colors.muted}
                keyboardType="phone-pad"
                textContentType="telephoneNumber"
                autoComplete="tel"
                autoFocus
                style={[styles.phoneInput, { color: colors.text }]}
              />
            </View>
            {error !== '' && <Text style={[styles.error, { color: colors.danger, textAlign }]}>{error}</Text>}

            {button(t('sendCode'), () => sendCode('whatsapp'), isValidLocal(digits) && check.status === 'ready')}
          </>
        )}

        {step === 'code' && (
          <>
            <Text style={[styles.title, { color: colors.text, textAlign }]}>{t('enterCode')}</Text>
            <Text style={[styles.hint, { color: colors.muted, textAlign }]}>
              {(channel === 'whatsapp' ? t('codeSentWhatsApp') : t('codeSentSms')).replace(
                '{phone}',
                `\u2066${displayPhone(phone)}\u2069`,
              )}
            </Text>

            <TextInput
              value={code}
              onChangeText={onCodeChange}
              keyboardType="number-pad"
              textContentType="oneTimeCode"
              autoComplete="sms-otp"
              maxLength={CODE_LENGTH}
              autoFocus
              editable={!busy}
              placeholder="••••••"
              placeholderTextColor={colors.muted}
              style={[styles.codeInput, { color: colors.text, backgroundColor: colors.card, borderColor: error ? colors.danger : colors.border }]}
            />
            {error !== '' && <Text style={[styles.error, { color: colors.danger, textAlign }]}>{error}</Text>}
            {busy && <ActivityIndicator color={colors.muted} />}

            {secondsLeft > 0 ? (
              <Text style={[styles.hint, { color: colors.muted, textAlign }]}>
                {t('resendIn').replace('{seconds}', String(secondsLeft))}
              </Text>
            ) : (
              <View style={styles.links}>
                <Pressable
                  onPress={() => sendCode('whatsapp')}
                  disabled={busy || check.status !== 'ready'}
                  hitSlop={6}>
                  <Text style={[styles.link, { color: colors.tint, textAlign }]}>{t('resendWhatsApp')}</Text>
                </Pressable>
                <Pressable onPress={() => sendCode('sms')} disabled={busy || check.status !== 'ready'} hitSlop={6}>
                  <Text style={[styles.link, { color: colors.tint, textAlign }]}>{t('sendSmsInstead')}</Text>
                </Pressable>
              </View>
            )}

            <Pressable
              onPress={() => {
                setStep('phone');
                setError('');
              }}
              hitSlop={6}>
              <Text style={[styles.link, { color: colors.muted, textAlign }]}>{t('changeNumber')}</Text>
            </Pressable>
          </>
        )}

        {step !== 'name' && <BotCheck key={checkRound} onChange={setCheck} />}

        {step === 'name' && (
          <>
            <Text style={[styles.title, { color: colors.text, textAlign }]}>{t('yourName')}</Text>
            <Text style={[styles.hint, { color: colors.muted, textAlign }]}>{t('nameHint')}</Text>
            <TextInput
              value={name}
              onChangeText={setName}
              placeholder={t('namePlaceholder')}
              placeholderTextColor={colors.muted}
              textContentType="name"
              autoComplete="name"
              autoFocus
              maxLength={60}
              style={[styles.input, { color: colors.text, backgroundColor: colors.card, borderColor: colors.border, textAlign }]}
            />
            {error !== '' && <Text style={[styles.error, { color: colors.danger, textAlign }]}>{error}</Text>}
            {button(t('continue'), submitName, name.trim().length >= 2)}
          </>
        )}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
  },
  content: {
    gap: 14,
    padding: 24,
  },
  icon: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 64,
    height: 64,
    borderRadius: 32,
    marginBottom: 6,
  },
  title: {
    fontSize: 30,
    fontWeight: '800',
  },
  hint: {
    fontSize: 15,
    lineHeight: 21,
  },
  phoneBox: {
    flexDirection: 'row',
    alignItems: 'center',
    direction: 'ltr',
    marginTop: 8,
    borderWidth: 1,
    borderRadius: 16,
  },
  prefix: {
    fontSize: 17,
    fontWeight: '600',
    paddingHorizontal: 14,
    paddingVertical: 16,
    borderRightWidth: 1,
  },
  phoneInput: {
    flex: 1,
    fontSize: 19,
    letterSpacing: 1,
    paddingHorizontal: 14,
    paddingVertical: 14,
    textAlign: 'left',
    writingDirection: 'ltr',
  },
  codeInput: {
    marginTop: 8,
    borderWidth: 1.5,
    borderRadius: 16,
    paddingVertical: 16,
    fontSize: 28,
    fontWeight: '700',
    letterSpacing: 12,
    textAlign: 'center',
    writingDirection: 'ltr',
  },
  input: {
    marginTop: 8,
    borderWidth: 1,
    borderRadius: 16,
    paddingHorizontal: 16,
    paddingVertical: 15,
    fontSize: 17,
  },
  error: {
    fontSize: 14,
    fontWeight: '600',
  },
  links: {
    gap: 12,
  },
  link: {
    fontSize: 15,
    fontWeight: '600',
  },
  button: {
    alignItems: 'center',
    justifyContent: 'center',
    height: 56,
    borderRadius: 28,
    marginTop: 8,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 17,
    fontWeight: '700',
  },
});