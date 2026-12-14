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
import VideoSlide from '@/components/video-slide';
import VideoViewer from '@/components/video-viewer';
import { PHOTO_BORDER } from '@/constants/colors';
import type { ProductVideo } from '@/data/types';
import { useSettings } from '@/settings/settings-context';

type Props = {
  photos: string[];
  // The product's video, a slide of its own: first or after the photos.
  video?: ProductVideo | null;
  // False while another screen is in front: the video then pauses.
  focused?: boolean;
  // The width of the photos with their border; they are TALL times as high as wide.
  size: number;
};

type Slide = { kind: 'photo'; uri: string; photoIndex: number } | { kind: 'video'; uri: string };

// The coloured border around the photos (PHOTO_BORDER), and the photos' round corners.
const BORDER = 3;
const RADIUS = 14;
// The photos' height for their width: a little taller than square (5:6), as clothes are.
const TALL = 1.2;

// Big photos, a little taller than wide, that swipe sideways one at a time, with a dot for each photo.
// Tapping a photo opens it full screen, where it can be zoomed. The video plays without
// sound while it's in view; tapping it opens it full screen with sound.
export default function PhotoCarousel({ photos, video, focused = true, size: outer }: Props) {
  const { colors, isRTL } = useSettings();
  // One photo's width inside the border.
  const size = outer - BORDER * 2;
  const height = Math.round(size * TALL);
  const [index, setIndex] = useState(0);
  // The photo opened full screen, or null.
  const [viewing, setViewing] = useState<number | null>(null);
  // Where the video was when it was opened full screen, or null.
  const [watchingFrom, setWatchingFrom] = useState<number | null>(null);
  const photoSlides: Slide[] = photos.map((uri, photoIndex) => ({ kind: 'photo', uri, photoIndex }));
  const slides: Slide[] = video
    ? video.first
      ? [{ kind: 'video', uri: video.url }, ...photoSlides]
      : [...photoSlides, { kind: 'video', uri: video.url }]
    : photoSlides;

  function onScrollEnd(event: NativeSyntheticEvent<NativeScrollEvent>) {
    setIndex(Math.round(event.nativeEvent.contentOffset.x / size));
  }

  return (
    <View style={styles.wrapper}>
      {/* Like the Recently viewed row: left-to-right, mirrored ("inverted") for Arabic. */}
      <View style={[styles.frame, { width: outer, height: height + BORDER * 2 }]}>
        <FlatList
          horizontal
          pagingEnabled
          inverted={isRTL}
          data={slides}
          keyExtractor={(slide) => `${slide.kind}:${slide.uri}`}
          showsHorizontalScrollIndicator={false}
          onMomentumScrollEnd={onScrollEnd}
          style={[styles.list, { width: size, height, backgroundColor: colors.surface }]}
          renderItem={({ item, index: slideIndex }) =>
            item.kind === 'video' && video ? (
              <VideoSlide
                video={video}
                width={size}
                height={height}
                active={focused && slideIndex === index && watchingFrom === null && viewing === null}
                onOpen={setWatchingFrom}
              />
            ) : item.kind === 'photo' ? (
              <Pressable onPress={() => setViewing(item.photoIndex)}>
                <Image source={{ uri: item.uri }} style={{ width: size, height }} contentFit="cover" transition={200} />
              </Pressable>
            ) : null
          }
        />
      </View>

      {slides.length > 1 && (
        <View style={styles.dots}>
          {slides.map((slide, n) => (
            <View
              key={`${slide.kind}:${slide.uri}`}
              style={[styles.dot, { backgroundColor: n === index ? colors.text : colors.border }]}
            />
          ))}
        </View>
      )}

      {viewing !== null && <PhotoViewer photos={photos} startIndex={viewing} onClose={() => setViewing(null)} />}
      {watchingFrom !== null && video && (
        <VideoViewer video={video} startAt={watchingFrom} onClose={() => setWatchingFrom(null)} />
      )}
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