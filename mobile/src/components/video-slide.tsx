import Ionicons from '@expo/vector-icons/Ionicons';
import { useEvent } from 'expo';
import { Image } from 'expo-image';
import { useVideoPlayer, VideoView } from 'expo-video';
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import type { ProductVideo } from '@/data/types';
import { useSettings } from '@/settings/settings-context';

type Props = {
  video: ProductVideo;
  width: number;
  height: number;
  // Plays only while it's the slide in view and the screen is in front.
  active: boolean;
  // Tapped: full screen with sound (VideoViewer), from this second.
  onOpen: (seconds: number) => void;
};

// The product's video as one slide of the photo carousel: it plays on a loop without
// sound while it is in view, with its cover picture until the first frame shows.
export default function VideoSlide({ video, width, height, active, onOpen }: Props) {
  const { t } = useSettings();
  const player = useVideoPlayer(video.url, (created) => {
    created.muted = true;
    created.loop = true;
    // Mixes with music the customer is playing instead of stopping it: there's no sound.
    created.audioMixingMode = 'mixWithOthers';
  });
  const { muted } = useEvent(player, 'mutedChange', { muted: player.muted });
  const [shown, setShown] = useState(false);

  useEffect(() => {
    if (active) player.play();
    else player.pause();
  }, [active, player]);

  return (
    <Pressable
      onPress={() => onOpen(player.currentTime)}
      accessibilityRole="button"
      accessibilityLabel={t('playVideo')}
      style={{ width, height }}>
      <VideoView
        player={player}
        style={StyleSheet.absoluteFill}
        contentFit="cover"
        nativeControls={false}
        fullscreenOptions={{ enable: false }}
        allowsPictureInPicture={false}
        surfaceType="textureView"
        onFirstFrameRender={() => setShown(true)}
      />
      {!shown && video.cover && (
        <Image source={{ uri: video.cover }} style={StyleSheet.absoluteFill} contentFit="cover" />
      )}
      <View style={styles.badge} pointerEvents="none">
        <Ionicons name="play" size={14} color="#FFFFFF" />
      </View>
      <Pressable
        onPress={() => {
          player.muted = !muted;
        }}
        hitSlop={10}
        accessibilityRole="button"
        accessibilityLabel={muted ? t('soundOn') : t('soundOff')}
        style={styles.sound}>
        <Ionicons name={muted ? 'volume-mute' : 'volume-high'} size={18} color="#FFFFFF" />
      </Pressable>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  badge: {
    position: 'absolute',
    top: 12,
    left: 12,
    alignItems: 'center',
    justifyContent: 'center',
    width: 28,
    height: 28,
    borderRadius: 14,
    backgroundColor: 'rgba(0, 0, 0, 0.45)',
  },
  sound: {
    position: 'absolute',
    bottom: 12,
    right: 12,
    alignItems: 'center',
    justifyContent: 'center',
    width: 36,
    height: 36,
    borderRadius: 18,
    backgroundColor: 'rgba(0, 0, 0, 0.45)',
  },
});
