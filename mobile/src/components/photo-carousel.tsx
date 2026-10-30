import { Image } from 'expo-image';
import { useState } from 'react';
import {
  FlatList,
  Pressable,
  StyleSheet,
  View,
  type NativeScrollEvent,
  type NativeSyntheticEvent,
} from 'react-native';

import PhotoViewer from '@/components/photo-viewer';
import { useSettings } from '@/settings/settings-context';

type Props = {
  photos: string[];
  // The width of one photo; the photos are square.
  size: number;
};

// Big square photos that swipe sideways one at a time, with a dot for each photo.
// Tapping a photo opens it full screen, where it can be zoomed.
export default function PhotoCarousel({ photos, size }: Props) {
  const { colors, isRTL } = useSettings();
  const [index, setIndex] = useState(0);
  const [viewing, setViewing] = useState(false);

  function onScrollEnd(event: NativeSyntheticEvent<NativeScrollEvent>) {
    setIndex(Math.round(event.nativeEvent.contentOffset.x / size));
  }

  return (
    <View style={styles.wrapper}>
      {/* Like the Recently viewed row: left-to-right, mirrored ("inverted") for Arabic. */}
      <FlatList
        horizontal
        pagingEnabled
        inverted={isRTL}
        data={photos}
        keyExtractor={(uri) => uri}
        showsHorizontalScrollIndicator={false}
        onMomentumScrollEnd={onScrollEnd}
        style={[styles.list, { width: size, height: size, backgroundColor: colors.surface }]}
        renderItem={({ item }) => (
          <Pressable onPress={() => setViewing(true)}>
            <Image source={{ uri: item }} style={{ width: size, height: size }} contentFit="cover" transition={200} />
          </Pressable>
        )}
      />

      {photos.length > 1 && (
        <View style={styles.dots}>
          {photos.map((uri, n) => (
            <View key={uri} style={[styles.dot, { backgroundColor: n === index ? colors.text : colors.border }]} />
          ))}
        </View>
      )}

      {viewing && <PhotoViewer photos={photos} startIndex={index} onClose={() => setViewing(false)} />}
    </View>
  );
}

const styles = StyleSheet.create({
  wrapper: {
    alignItems: 'center',
    gap: 10,
  },
  list: {
    direction: 'ltr',
    borderRadius: 26,
    overflow: 'hidden',
  },
  dots: {
    flexDirection: 'row',
    gap: 6,
  },
  dot: {
    width: 7,
    height: 7,
    borderRadius: 4,
  },
});