import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import StoreRating from '@/components/store-rating';
import type { Store } from '@/data/types';
import { useFavorites } from '@/favorites/favorites-context';
import { useSettings } from '@/settings/settings-context';

// One store in a list (Search and Favorites): photo, name, rating and area, with a ♡ to save it.
export default function StoreRow({ store }: { store: Store }) {
  const { colors, isRTL, t } = useSettings();
  const { isFavoriteStore, toggleStore } = useFavorites();
  const favorite = isFavoriteStore(store.id);
  const textAlign = 'left';

  return (
    <Pressable
      onPress={() => router.push({ pathname: '/store/[id]', params: { id: store.id } })}
      style={[styles.row, { backgroundColor: colors.card, borderColor: colors.border }]}>
      <View style={[styles.ring, { borderColor: colors.tint }]}>
        <Image source={store.photo} style={styles.photo} contentFit="cover" />
      </View>

      <View style={styles.text}>
        <Text numberOfLines={1} style={[styles.name, { color: colors.text, textAlign }]}>
          {store.name}
        </Text>
        <StoreRating rating={store.rating} count={store.ratingCount} size={14} />
        {store.area && (
          <View style={styles.area}>
            <Ionicons name="location-outline" size={13} color={colors.muted} />
            <Text style={[styles.areaText, { color: colors.muted }]}>{t(store.area)}</Text>
          </View>
        )}
      </View>

      <Pressable
        onPress={() => toggleStore(store.id)}
        hitSlop={8}
        accessibilityLabel={favorite ? t('removeFavorite') : t('addFavorite')}
        style={[styles.heart, { backgroundColor: favorite ? colors.accent : colors.surface }]}>
        <Ionicons name={favorite ? 'heart' : 'heart-outline'} size={20} color={favorite ? '#FFFFFF' : colors.text} />
      </Pressable>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
    borderRadius: 22,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 14,
  },
  ring: {
    padding: 2,
    borderWidth: 2,
    borderRadius: 34,
  },
  photo: {
    width: 56,
    height: 56,
    borderRadius: 28,
  },
  text: {
    flex: 1,
    gap: 3,
  },
  name: {
    fontSize: 17,
    fontWeight: '700',
  },
  area: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 3,
  },
  areaText: {
    fontSize: 13,
  },
  heart: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 40,
    height: 40,
    borderRadius: 20,
  },
});