import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { useState } from 'react';
import {
  FlatList,
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  useWindowDimensions,
  View,
  type NativeScrollEvent,
  type NativeSyntheticEvent,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useSettings } from '@/settings/settings-context';

type Props = {
  photos: string[];
  // The photo that was tapped.
  startIndex: number;
  onClose: () => void;
};

// The product's photos full screen on black: swipe between them, pinch to zoom in.
// Pinch uses the iPhone's own zoom (maximumZoomScale), which Android's ScrollView doesn't have,
// so on Android the photos open full screen without pinch for now.
export default function PhotoViewer({ photos, startIndex, onClose }: Props) {
  const { isRTL, t } = useSettings();
  const insets = useSafeAreaInsets();
  const { width, height } = useWindowDimensions();
  const [index, setIndex] = useState(startIndex);

  function onScrollEnd(event: NativeSyntheticEvent<NativeScrollEvent>) {
    setIndex(Math.round(event.nativeEvent.contentOffset.x / width));
  }

  return (
    <Modal animationType="fade" presentationStyle="fullScreen" onRequestClose={onClose} statusBarTranslucent>
      <View style={styles.screen}>
        {/* Like the photo row on the product page: left-to-right, mirrored ("inverted") for Arabic. */}
        <FlatList
          horizontal
          pagingEnabled
          inverted={isRTL}
          data={photos}
          keyExtractor={(uri) => uri}
          initialScrollIndex={startIndex}
          getItemLayout={(_, i) => ({ length: width, offset: width * i, index: i })}
          showsHorizontalScrollIndicator={false}
          onMomentumScrollEnd={onScrollEnd}
          style={styles.list}
          renderItem={({ item }) => (
            <ScrollView
              style={{ width, height }}
              contentContainerStyle={{ width, height }}
              maximumZoomScale={4}
              minimumZoomScale={1}
              centerContent
              bouncesZoom
              showsHorizontalScrollIndicator={false}
              showsVerticalScrollIndicator={false}>
              <Image source={{ uri: item }} style={{ width, height }} contentFit="contain" />
            </ScrollView>
          )}
        />

        <View style={[styles.top, { top: insets.top + 10 }]}>
          {photos.length > 1 && (
            <Text style={styles.counter}>
              {index + 1} / {photos.length}
            </Text>
          )}
          <View style={styles.spacer} />
          <Pressable onPress={onClose} hitSlop={10} accessibilityLabel={t('close')} style={styles.close}>
            <Ionicons name="close" size={26} color="#FFFFFF" />
          </Pressable>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    backgroundColor: '#000000',
  },
  list: {
    direction: 'ltr',
  },
  top: {
    position: 'absolute',
    left: 16,
    right: 16,
    flexDirection: 'row',
    alignItems: 'center',
  },
  counter: {
    color: '#FFFFFF',
    fontSize: 15,
    fontWeight: '600',
  },
  spacer: {
    flex: 1,
  },
  close: {
    alignItems: 'center',
    justifyContent: 'center',
    width: 42,
    height: 42,
    borderRadius: 21,
    backgroundColor: 'rgba(255, 255, 255, 0.2)',
  },
});