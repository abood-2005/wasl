import { Link } from 'expo-router';
import { ScrollView, StyleSheet, Text } from 'react-native';

import ChoiceRow from '@/components/choice-row';
import type { Language } from '@/i18n/strings';
import { useSettings, type ThemeChoice } from '@/settings/settings-context';

export default function ProfileScreen() {
  const { theme, language, isRTL, colors, t, setTheme, setLanguage } = useSettings();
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

  return (
    <ScrollView style={{ backgroundColor: colors.background }} contentContainerStyle={styles.container}>
      <Text style={[styles.heading, { color: colors.text, textAlign }]}>{t('appearance')}</Text>
      <ChoiceRow options={themeOptions} selected={theme} onSelect={setTheme} />

      <Text style={[styles.heading, { color: colors.text, textAlign }]}>{t('language')}</Text>
      <ChoiceRow options={languageOptions} selected={language} onSelect={setLanguage} />

      <Link href="/orders" style={[styles.link, { color: colors.tint, textAlign }]}>
        {t('myOrders')}
      </Link>
      <Link href="/sign-in" style={[styles.link, { color: colors.tint, textAlign }]}>
        {t('signIn')}
      </Link>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    gap: 12,
    padding: 20,
  },
  heading: {
    fontSize: 17,
    fontWeight: '600',
    marginTop: 8,
  },
  link: {
    fontSize: 16,
    marginTop: 12,
  },
});