import AsyncStorage from '@react-native-async-storage/async-storage';
import { getLocales } from 'expo-localization';
import { createContext, useContext, useEffect, useState, type PropsWithChildren } from 'react';
import { useColorScheme } from 'react-native';

import { palettes, type Palette } from '@/constants/colors';
import { strings, type Language, type StringKey } from '@/i18n/strings';

export type ThemeChoice = 'system' | 'light' | 'dark';

type Settings = {
  theme: ThemeChoice;
  language: Language;
  isDark: boolean;
  isRTL: boolean;
  colors: Palette;
  t: (key: StringKey) => string;
  setTheme: (theme: ThemeChoice) => void;
  setLanguage: (language: Language) => void;
};

const THEME_KEY = 'wasl.theme';
const LANGUAGE_KEY = 'wasl.language';

const SettingsContext = createContext<Settings | null>(null);

function deviceLanguage(): Language {
  return getLocales()[0]?.languageCode === 'ar' ? 'ar' : 'en';
}

export function SettingsProvider({ children }: PropsWithChildren) {
  const systemScheme = useColorScheme();
  // Light until the customer chooses otherwise in Profile (not the phone's own setting).
  const [theme, setThemeState] = useState<ThemeChoice>('light');
  const [language, setLanguageState] = useState<Language>(deviceLanguage);
  const [loaded, setLoaded] = useState(false);

  // Read the choices saved on the phone once, when the app opens.
  useEffect(() => {
    Promise.all([AsyncStorage.getItem(THEME_KEY), AsyncStorage.getItem(LANGUAGE_KEY)])
      .then(([savedTheme, savedLanguage]) => {
        if (savedTheme === 'system' || savedTheme === 'light' || savedTheme === 'dark') {
          setThemeState(savedTheme);
        }
        if (savedLanguage === 'en' || savedLanguage === 'ar') {
          setLanguageState(savedLanguage);
        }
      })
      .finally(() => setLoaded(true));
  }, []);

  if (!loaded) {
    return null;
  }

  const isDark = theme === 'system' ? systemScheme === 'dark' : theme === 'dark';

  const value: Settings = {
    theme,
    language,
    isDark,
    isRTL: language === 'ar',
    colors: palettes[isDark ? 'dark' : 'light'],
    t: (key) => strings[language][key],
    setTheme: (next) => {
      setThemeState(next);
      AsyncStorage.setItem(THEME_KEY, next);
    },
    setLanguage: (next) => {
      setLanguageState(next);
      AsyncStorage.setItem(LANGUAGE_KEY, next);
    },
  };

  return <SettingsContext.Provider value={value}>{children}</SettingsContext.Provider>;
}

export function useSettings() {
  const settings = useContext(SettingsContext);
  if (!settings) {
    throw new Error('useSettings must be used inside SettingsProvider');
  }
  return settings;
}