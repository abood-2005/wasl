import Ionicons from '@expo/vector-icons/Ionicons';
import { useEffect, useState } from 'react';
import { ActivityIndicator, FlatList, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import EmptyState from '@/components/empty-state';
import { useTabBarSpace } from '@/components/floating-tab-bar';
import StoreRow from '@/components/store-row';
import { fetchStores } from '@/data/products-api';
import type { Store } from '@/data/types';
import { useSettings } from '@/settings/settings-context';

export default function SearchScreen() {
  const { colors, isRTL, t } = useSettings();
  const insets = useSafeAreaInsets();
  const tabBarSpace = useTabBarSpace();
  const textAlign = isRTL ? 'right' : 'left';

  const [text, setText] = useState('');
  const [query, setQuery] = useState('');
  const [stores, setStores] = useState<Store[]>([]);
  const [loading, setLoading] = useState(true);

  // Search a moment after the customer stops typing.
  useEffect(() => {
    const timer = setTimeout(() => setQuery(text.trim()), 250);
    return () => clearTimeout(timer);
  }, [text]);

  useEffect(() => {
    let current = true;
    setLoading(true);
    fetchStores(query).then((found) => {
      if (!current) return;
      setStores(found);
      setLoading(false);
    });
    return () => {
      current = false;
    };
  }, [query]);

  return (
    <View style={[styles.screen, { backgroundColor: colors.background, paddingTop: insets.top }]}>
      <Text style={[styles.title, { color: colors.text, textAlign }]}>{t('tabSearch')}</Text>

      <View style={[styles.searchBox, { backgroundColor: colors.card, borderColor: colors.border }]}>
        <Ionicons name="search" size={18} color={colors.muted} />
        <TextInput
          value={text}
          onChangeText={setText}
          placeholder={t('searchStores')}
          placeholderTextColor={colors.muted}
          returnKeyType="search"
          autoCorrect={false}
          style={[styles.input, { color: colors.text, textAlign }]}
        />
        {text !== '' && (
          <Pressable onPress={() => setText('')} hitSlop={8} accessibilityLabel={t('clear')}>
            <Ionicons name="close-circle" size={20} color={colors.muted} />
          </Pressable>
        )}
      </View>

      <FlatList
        data={stores}
        keyExtractor={(store) => store.id}
        renderItem={({ item }) => <StoreRow store={item} />}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
        contentContainerStyle={[styles.list, { paddingBottom: tabBarSpace }]}
        ListHeaderComponent={
          <Text style={[styles.section, { color: colors.muted, textAlign }]}>
            {query === '' ? t('allStores') : t('searchResults')}
          </Text>
        }
        ListEmptyComponent={
          loading ? (
            <ActivityIndicator style={styles.spinner} color={colors.muted} />
          ) : (
            <EmptyState icon="storefront-outline" title={t('noStoresFound')} hint={t('noStoresFoundHint')} />
          )
        }
      />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
  },
  title: {
    fontSize: 32,
    fontWeight: '800',
    paddingHorizontal: 16,
    paddingTop: 12,
  },
  searchBox: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    marginHorizontal: 16,
    marginTop: 12,
    borderWidth: StyleSheet.hairlineWidth,
    borderRadius: 16,
    paddingHorizontal: 14,
  },
  input: {
    flex: 1,
    fontSize: 16,
    paddingVertical: 13,
  },
  list: {
    gap: 12,
    padding: 16,
  },
  section: {
    fontSize: 14,
    fontWeight: '600',
  },
  spinner: {
    marginTop: 32,
  },
});