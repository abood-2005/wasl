import Ionicons from '@expo/vector-icons/Ionicons';
import { useState } from 'react';
import { Modal, Platform, Pressable, ScrollView, StyleSheet, Switch, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import MarkLoader from '@/components/mark-loader';
import type { StringKey } from '@/i18n/strings';
import { useSettings } from '@/settings/settings-context';

type Props<Reason extends string> = {
  title: StringKey;
  // What is sent, or what happens then.
  hint: StringKey;
  reasons: { value: Reason; label: StringKey }[];
  // Offers "Don't show me this person's reviews".
  canHidePerson?: boolean;
  // Sends the report; the sheet says so when it fails. True: then ask "Hide this review?".
  onSend: (reason: Reason, hidePerson: boolean) => Promise<boolean | void>;
  // `sent`: closed after the report was sent. `hide`: the customer chose to hide it.
  onClose: (sent: boolean, hide: boolean) => void;
};

// Reporting a review or an answer of the assistant: why, then Send. Shown only while open.
export default function ReportSheet<Reason extends string>({
  title,
  hint,
  reasons,
  canHidePerson = false,
  onSend,
  onClose,
}: Props<Reason>) {
  const { colors, isRTL, t } = useSettings();
  const insets = useSafeAreaInsets();
  const [reason, setReason] = useState<Reason | null>(null);
  const [hidePerson, setHidePerson] = useState(false);
  const [state, setState] = useState<'choosing' | 'sending' | 'failed' | 'asking' | 'sent'>('choosing');
  const canSend = reason !== null && state !== 'sending';

  async function send() {
    if (reason === null || state === 'sending') return;
    setState('sending');
    try {
      const ask = await onSend(reason, hidePerson);
      setState(ask ? 'asking' : 'sent');
    } catch {
      setState('failed');
    }
  }

  // Not while sending, so the page knows whether it was sent.
  const done = state === 'sent' || state === 'asking';
  const close = () => {
    if (state !== 'sending') onClose(done, false);
  };

  return (
    <Modal animationType="slide" presentationStyle="pageSheet" onRequestClose={close}>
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
          <Text style={[styles.title, { color: colors.text }]}>{t(title)}</Text>
          <Pressable onPress={close} hitSlop={12} accessibilityRole="button" accessibilityLabel={t('close')}>
            <Ionicons name="close" size={26} color={colors.text} />
          </Pressable>
        </View>

        {done ? (
          <View style={styles.sent} accessibilityLiveRegion="polite">
            <Ionicons name="checkmark-circle" size={48} color={colors.tint} />
            <Text style={[styles.sentTitle, { color: colors.text }]}>{t('reportSent')}</Text>
            <Text style={[styles.sentText, { color: colors.muted }]}>{t(state === 'asking' ? 'hideReview' : 'reportSentHint')}</Text>
          </View>
        ) : (
          <ScrollView contentContainerStyle={styles.body}>
            <Text style={[styles.hint, { color: colors.muted, textAlign: 'left' }]}>{t(hint)}</Text>
            <View accessibilityRole="radiogroup" style={styles.reasons}>
              {reasons.map((option) => {
                const chosen = reason === option.value;
                return (
                  <Pressable
                    key={option.value}
                    onPress={() => setReason(option.value)}
                    accessibilityRole="radio"
                    accessibilityState={{ checked: chosen }}
                    style={[
                      styles.reason,
                      { backgroundColor: colors.card, borderColor: chosen ? colors.tint : colors.border },
                    ]}>
                    <Text style={[styles.reasonText, { color: colors.text, textAlign: 'left' }]}>
                      {t(option.label)}
                    </Text>
                    <Ionicons
                      name={chosen ? 'radio-button-on' : 'radio-button-off'}
                      size={20}
                      color={chosen ? colors.tint : colors.muted}
                    />
                  </Pressable>
                );
              })}
            </View>
            {canHidePerson && (
              <View style={styles.hideRow}>
                <Text style={[styles.reasonText, { color: colors.text, textAlign: 'left' }]}>{t('reportHidePerson')}</Text>
                <Switch
                  value={hidePerson}
                  onValueChange={setHidePerson}
                  accessibilityLabel={t('reportHidePerson')}
                  trackColor={{ true: colors.tint }}
                />
              </View>
            )}
            {state === 'failed' && (
              <Text accessibilityLiveRegion="polite" style={[styles.failed, { color: colors.danger, textAlign: 'left' }]}>
                {t('reportFailed')}
              </Text>
            )}
          </ScrollView>
        )}

        <View style={styles.footer}>
          {state === 'asking' ? (
            <View style={styles.choice}>
              <Pressable
                onPress={close}
                accessibilityRole="button"
                style={[styles.button, styles.half, { backgroundColor: colors.surface }]}>
                <Text style={[styles.buttonText, { color: colors.text }]}>{t('hideReviewNo')}</Text>
              </Pressable>
              <Pressable
                onPress={() => onClose(true, true)}
                accessibilityRole="button"
                style={[styles.button, styles.half, { backgroundColor: colors.tint }]}>
                <Text style={styles.buttonText}>{t('hideReviewYes')}</Text>
              </Pressable>
            </View>
          ) : state === 'sent' ? (
            <Pressable
              onPress={close}
              accessibilityRole="button"
              style={[styles.button, { backgroundColor: colors.tint }]}>
              <Text style={styles.buttonText}>{t('close')}</Text>
            </Pressable>
          ) : (
            <Pressable
              onPress={send}
              disabled={!canSend}
              accessibilityRole="button"
              accessibilityState={{ disabled: !canSend }}
              style={[styles.button, { backgroundColor: canSend ? colors.tint : colors.surface }]}>
              {state === 'sending' ? (
                <MarkLoader size={24} />
              ) : (
                <Text style={[styles.buttonText, !canSend && { color: colors.muted }]}>{t('reportSend')}</Text>
              )}
            </Pressable>
          )}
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
    gap: 16,
    padding: 16,
  },
  hint: {
    fontSize: 14,
    lineHeight: 20,
  },
  reasons: {
    gap: 10,
  },
  reason: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    minHeight: 52,
    borderRadius: 16,
    borderWidth: 1,
    paddingHorizontal: 16,
    paddingVertical: 12,
  },
  reasonText: {
    flex: 1,
    fontSize: 16,
  },
  hideRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingHorizontal: 4,
  },
  failed: {
    fontSize: 14,
    fontWeight: '600',
  },
  sent: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 10,
    padding: 32,
  },
  sentTitle: {
    fontSize: 18,
    fontWeight: '700',
    textAlign: 'center',
  },
  sentText: {
    fontSize: 15,
    lineHeight: 22,
    textAlign: 'center',
  },
  footer: {
    paddingHorizontal: 16,
    paddingTop: 8,
  },
  choice: {
    flexDirection: 'row',
    gap: 12,
  },
  half: {
    flex: 1,
  },
  button: {
    alignItems: 'center',
    justifyContent: 'center',
    height: 52,
    borderRadius: 26,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 16,
    fontWeight: '700',
  },
});
