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
import { PHOTO_BORDER } from '@/constants/colors';
import { useSettings } from '@/settings/settings-context';

type Props = {
  photos: string[];
  // The width of the photos with their border; the photos are square.
  size: number;
};

// The coloured border around the photos (PHOTO_BORDER), and the photos' round corners.
const BORDER = 3;
const RADIUS = 14;

// Big square photos that swipe sideways one at a time, with a dot for each photo.
// Tapping a photo opens it full screen, where it can be zoomed.
export default function PhotoCarousel({ photos, size: outer }: Props) {
  const { colors, isRTL } = useSettings();
  // One photo's width inside the border.
  const size = outer - BORDER * 2;
  const [index, setIndex] = useState(0);
  const [viewing, setViewing] = useState(false);

  function onScrollEnd(event: NativeSyntheticEvent<NativeScrollEvent>) {
    setIndex(Math.round(event.nativeEvent.contentOffset.x / size));
  }

  return (
    <View style={styles.wrapper}>
      {/* Like the Recently viewed row: left-to-right, mirrored ("inverted") for Arabic. */}
      <View style={[styles.frame, { width: outer, height: outer }]}>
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
      </View>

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
  frame: {
    borderWidth: BORDER,
    borderColor: PHOTO_BORDER,
    borderRadius: RADIUS + BORDER,
  },
  list: {
    // Only the photo's height: a list stretches to fill its box otherwise.
    flexGrow: 0,
    direction: 'ltr',
    borderRadius: RADIUS,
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