import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { router } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import {
  Alert,
  FlatList,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  useWindowDimensions,
  View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { track } from '@/analytics/analytics';
import { useAuth } from '@/auth/auth-context';
import AssistantButton from '@/components/assistant-button';
import EmptyState from '@/components/empty-state';
import ErrorState from '@/components/error-state';
import { useTabBarSpace } from '@/components/floating-tab-bar';
import MarkLoader from '@/components/mark-loader';
import ProductCard from '@/components/product-card';
import StoreRow from '@/components/store-row';
import { ApiError } from '@/data/api-client';
import { searchByPhoto, useAssistantOn } from '@/data/assistant-api';
import { openLegalPage } from '@/constants/legal';
import { fetchStores } from '@/data/products-api';
import type { ProductCardItem, Store } from '@/data/types';
import type { StringKey } from '@/i18n/strings';
import { useAiPermission } from '@/settings/ai-permission';
import { useSettings } from '@/settings/settings-context';
import { tapFeedback } from '@/utils/haptics';
import { pickProductPhoto } from '@/utils/product-photo';

const GUTTER = 16;
const GAP = 14;

// A search by photo from the camera button in the search bar: the customer's photo (the smaller
// copy on the phone) and the products that look most like it (backend/ai_photo.py, Voyage AI).
type PhotoSearch = {
  uri: string;
  products: ProductCardItem[];
  searching: boolean;
  notice: StringKey | null;
};

export default function SearchScreen() {
  const { customer } = useAuth();
  const { colors, language, t } = useSettings();
  const insets = useSafeAreaInsets();
  const tabBarSpace = useTabBarSpace();
  const { width } = useWindowDimensions();
  const cardWidth = (width - GUTTER * 2 - GAP) / 2;
  const photoOn = useAssistantOn();
  const { allowed, setAllowed } = useAiPermission(customer?.phone);
  const textAlign = 'left';

  const [text, setText] = useState('');
  const [query, setQuery] = useState('');
  const [stores, setStores] = useState<Store[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  // Raised by Try again, to search once more.
  const [attempt, setAttempt] = useState(0);
  // While set, the page shows the photo's products instead of the stores.
  const [photo, setPhoto] = useState<PhotoSearch | null>(null);
  const [photosLeft, setPhotosLeft] = useState<number | null>(null);
  // Counts photo searches, so an answer that comes after the customer closed it is dropped.
  const photoRun = useRef(0);

  // Search a moment after the customer stops typing.
  useEffect(() => {
    const timer = setTimeout(() => setQuery(text.trim()), 250);
    return () => clearTimeout(timer);
  }, [text]);

  useEffect(() => {
    let current = true;
    setLoading(true);
    setFailed(false);
    fetchStores(query)
      .then((found) => {
        if (!current) return;
        setStores(found);
        setLoading(false);
      })
      .catch(() => {
        if (!current) return;
        setStores([]);
        setFailed(true);
        setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [query, attempt]);

  // Typing goes back to the stores.
  function changeText(value: string) {
    if (photo) closePhoto();
    setText(value);
  }

  function closePhoto() {
    photoRun.current += 1;
    setPhoto(null);
  }

  async function searchPhoto(source: 'camera' | 'library') {
    const token = customer?.token;
    if (!token) return;
    let picked;
    try {
      picked = await pickProductPhoto(source, t);
    } catch {
      picked = undefined;
    }
    if (picked === null) return;
    tapFeedback();
    const run = ++photoRun.current;
    setText('');
    if (!picked) {
      setPhoto({ uri: '', products: [], searching: false, notice: 'assistantBadPhoto' });
      return;
    }
    setPhoto({ uri: picked.uri, products: [], searching: true, notice: null });
    let found: Pick<PhotoSearch, 'products' | 'notice'>;
    try {
      const answer = await searchByPhoto(token, picked.base64, language);
      found = { products: answer.products, notice: null };
      setPhotosLeft(answer.photosLeft);
      track('photo_search_completed', { product_count: answer.products.length });
    } catch (error) {
      if (error instanceof ApiError && error.code === 'ai_daily_limit') {
        found = { products: [], notice: 'assistantPhotoLimit' };
        setPhotosLeft(0);
      } else if (error instanceof ApiError && error.code === 'ai_bad_photo') {
        found = { products: [], notice: 'assistantBadPhoto' };
      } else {
        found = { products: [], notice: 'assistantBusy' };
      }
    }
    if (run !== photoRun.current) return;
    setPhoto({ uri: picked.uri, searching: false, ...found });
  }

  // The camera or the phone's photos (the web has no camera choice: it opens the file picker).
  // Search by photo is for signed-in customers, like the assistant: it uses their daily photos,
  // and the photo is sent only once they allowed it (settings/ai-permission.ts).
  function askForPhoto() {
    if (!customer) {
      Alert.alert(t('assistantPhoto'), t('photoSearchSignIn'), [
        { text: t('cancel'), style: 'cancel' },
        { text: t('signIn'), onPress: () => router.push('/sign-in') },
      ]);
      return;
    }
    if (!allowed) {
      Alert.alert(t('aiPermissionTitle'), `${t('aiPermissionPhoto')}\n\n${t('aiPermissionChat')}\n\n${t('aiPermissionNever')}`, [
        { text: t('aiPermissionNotNow'), style: 'cancel' },
        { text: t('privacyPolicy'), onPress: () => openLegalPage('privacy', language) },
        {
          text: t('aiPermissionAllow'),
          onPress: () => {
            setAllowed(true);
            choosePhoto();
          },
        },
      ]);
      return;
    }
    choosePhoto();
  }

  function choosePhoto() {
    if (photosLeft === 0) {
      setPhoto({ uri: '', products: [], searching: false, notice: 'assistantPhotoLimit' });
      return;
    }
    if (Platform.OS === 'web') {
      searchPhoto('library');
      return;
    }
    Alert.alert(t('assistantPhoto'), undefined, [
      { text: t('assistantTakePhoto'), onPress: () => searchPhoto('camera') },
      { text: t('assistantChoosePhoto'), onPress: () => searchPhoto('library') },
      { text: t('cancel'), style: 'cancel' },
    ]);
  }

  const searchBox = (
    <View style={[styles.searchBox, { backgroundColor: colors.card, borderColor: colors.border }]}>
      <Ionicons name="search" size={18} color={colors.muted} />
      <TextInput
        value={text}
        onChangeText={changeText}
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
      {photoOn && (
        <Pressable
          onPress={askForPhoto}
          disabled={photo?.searching}
          hitSlop={8}
          accessibilityRole="button"
          accessibilityLabel={t('assistantPhoto')}
          style={[styles.cameraButton, { borderColor: colors.border }]}>
          <Ionicons name="camera-outline" size={22} color={photo?.searching ? colors.muted : colors.text} />
        </Pressable>
      )}
    </View>
  );

  return (
    <View style={[styles.screen, { backgroundColor: colors.background, paddingTop: insets.top }]}>
      <Text style={[styles.title, { color: colors.text, textAlign }]}>{t('tabSearch')}</Text>
      {searchBox}

      {photo ? (
        <FlatList
          key="photo"
          data={photo.products}
          keyExtractor={(item) => item.id}
          numColumns={2}
          columnWrapperStyle={styles.gridRow}
          renderItem={({ item }) => <ProductCard product={item} width={cardWidth} />}
          keyboardShouldPersistTaps="handled"
          keyboardDismissMode="on-drag"
          contentContainerStyle={[styles.grid, { paddingBottom: tabBarSpace }]}
          ListHeaderComponent={
            <View style={styles.photoHeader}>
              {photo.uri !== '' && (
                <Image
                  source={photo.uri}
                  contentFit="cover"
                  style={[styles.photo, { backgroundColor: colors.surface }]}
                />
              )}
              <View style={styles.photoHeaderText}>
                <Text style={[styles.section, { color: colors.text, textAlign }]}>{t('photoResults')}</Text>
                {photosLeft !== null && !photo.searching && (
                  <Text style={[styles.photosLeft, { color: colors.muted, textAlign }]}>
                    {t('photoSearchesLeft').replace('{p}', String(photosLeft))}
                  </Text>
                )}
              </View>
              <Pressable
                onPress={closePhoto}
                hitSlop={8}
                accessibilityRole="button"
                accessibilityLabel={t('clear')}>
                <Ionicons name="close-circle" size={24} color={colors.muted} />
              </Pressable>
            </View>
          }
          ListEmptyComponent={
            photo.searching ? (
              <View style={styles.thinking}>
                <MarkLoader size={28} />
                <Text style={[styles.thinkingText, { color: colors.muted }]}>{t('photoSearching')}</Text>
              </View>
            ) : photo.notice ? (
              <Text style={[styles.notice, { color: colors.danger, textAlign }]}>{t(photo.notice)}</Text>
            ) : (
              <EmptyState icon="camera-outline" title={t('photoNoMatch')} hint={t('photoNoMatchHint')} />
            )
          }
        />
      ) : (
        <FlatList
          key="stores"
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
              <MarkLoader style={styles.spinner} />
            ) : failed ? (
              <ErrorState onRetry={() => setAttempt((n) => n + 1)} />
            ) : (
              <EmptyState icon="storefront-outline" title={t('noStoresFound')} hint={t('noStoresFoundHint')} />
            )
          }
        />
      )}
      <AssistantButton />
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
  // A thin line between the words and the camera, so it reads as its own button.
  cameraButton: {
    paddingStart: 10,
    paddingVertical: 4,
    borderStartWidth: StyleSheet.hairlineWidth,
  },
  list: {
    gap: 12,
    padding: 16,
  },
  grid: {
    gap: 20,
    padding: GUTTER,
  },
  gridRow: {
    gap: GAP,
  },
  section: {
    fontSize: 14,
    fontWeight: '600',
  },
  photoHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  photo: {
    width: 64,
    height: 64,
    borderRadius: 14,
  },
  photoHeaderText: {
    flex: 1,
    gap: 2,
  },
  photosLeft: {
    fontSize: 12,
  },
  thinking: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    marginTop: 12,
  },
  thinkingText: {
    fontSize: 14,
  },
  notice: {
    fontSize: 14,
    fontWeight: '600',
    marginTop: 12,
  },
  spinner: {
    marginTop: 32,
  },
});
