import Ionicons from '@expo/vector-icons/Ionicons';
import { useState } from 'react';
import { LayoutAnimation, Linking, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { FAQ, SUPPORT_EMAIL } from '@/i18n/faq-content';
import { useSettings } from '@/settings/settings-context';
import { useGlassTop } from '@/utils/glass-header';

// Help & FAQ (from Profile): the questions in groups; tapping one opens its answer. Ends with a
// button to email support.
export default function FaqScreen() {
  const { colors, language, t } = useSettings();
  const insets = useSafeAreaInsets();
  const top = useGlassTop();
  // The open questions, as "group-question" numbers.
  const [open, setOpen] = useState<Set<string>>(new Set());

  function toggle(key: string) {
    LayoutAnimation.configureNext(LayoutAnimation.Presets.easeInEaseOut);
    setOpen((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={[styles.content, { paddingTop: 16 + top, paddingBottom: insets.bottom + 24 }]}
      scrollIndicatorInsets={{ top }}>
      {FAQ[language].map((group, groupIndex) => (
        <View key={group.title} style={styles.group}>
          <Text style={[styles.groupTitle, { color: colors.muted, textAlign: 'left' }]}>{group.title}</Text>
          <View style={[styles.card, { backgroundColor: colors.card, borderColor: colors.border }]}>
            {group.items.map((item, index) => {
              const key = `${groupIndex}-${index}`;
              const isOpen = open.has(key);
              return (
                <View key={key}>
                  {index > 0 && <View style={[styles.divider, { backgroundColor: colors.border }]} />}
                  <Pressable
                    onPress={() => toggle(key)}
                    accessibilityRole="button"
                    accessibilityState={{ expanded: isOpen }}
                    style={styles.question}>
                    <Text style={[styles.questionText, { color: colors.text, textAlign: 'left' }]}>
                      {item.question}
                    </Text>
                    <Ionicons name={isOpen ? 'chevron-up' : 'chevron-down'} size={20} color={colors.muted} />
                  </Pressable>
                  {isOpen && (
                    <Text selectable style={[styles.answer, { color: colors.muted, textAlign: 'left' }]}>
                      {item.answer}
                    </Text>
                  )}
                </View>
              );
            })}
          </View>
        </View>
      ))}

      <View style={[styles.card, styles.help, { backgroundColor: colors.card, borderColor: colors.border }]}>
        <Text style={[styles.helpTitle, { color: colors.text }]}>{t('faqStillNeedHelp')}</Text>
        <Text style={[styles.helpHint, { color: colors.muted }]}>{SUPPORT_EMAIL}</Text>
        <Pressable
          onPress={() => Linking.openURL(`mailto:${SUPPORT_EMAIL}`).catch(() => {})}
          accessibilityRole="button"
          style={[styles.button, { backgroundColor: colors.tint }]}>
          <Ionicons name="mail-outline" size={20} color="#FFFFFF" />
          <Text style={styles.buttonText}>{t('emailUs')}</Text>
        </Pressable>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  content: {
    gap: 20,
    padding: 16,
  },
  group: {
    gap: 8,
  },
  groupTitle: {
    fontSize: 14,
    fontWeight: '600',
    paddingHorizontal: 4,
  },
  card: {
    borderRadius: 22,
    borderWidth: StyleSheet.hairlineWidth,
    paddingHorizontal: 16,
  },
  divider: {
    height: StyleSheet.hairlineWidth,
  },
  question: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    paddingVertical: 15,
  },
  questionText: {
    flex: 1,
    fontSize: 16,
    fontWeight: '600',
  },
  answer: {
    fontSize: 15,
    lineHeight: 22,
    paddingBottom: 15,
  },
  help: {
    alignItems: 'center',
    gap: 6,
    paddingVertical: 20,
  },
  helpTitle: {
    fontSize: 17,
    fontWeight: '700',
  },
  helpHint: {
    fontSize: 15,
  },
  button: {
    flexDirection: 'row',
    alignSelf: 'stretch',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    height: 54,
    marginTop: 10,
    borderRadius: 27,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 17,
    fontWeight: '700',
  },
});
