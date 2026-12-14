import Ionicons from '@expo/vector-icons/Ionicons';
import { useVideoPlayer, VideoView } from 'expo-video';
import { Modal, Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import type { ProductVideo } from '@/data/types';
import { useSettings } from '@/settings/settings-context';

type Props = {
  video: ProductVideo;
  // Where the carousel's copy was, so it carries on from there.
  startAt: number;
  onClose: () => void;
};

// The product's video full screen on black, with sound and the phone's own controls.
// Its own player: Android can't show one player in two views at once.
export default function VideoViewer({ video, startAt, onClose }: Props) {
  const { t } = useSettings();
  const insets = useSafeAreaInsets();
  const player = useVideoPlayer(video.url, (created) => {
    created.loop = true;
    created.currentTime = startAt;
    created.play();
  });

  return (
    <Modal animationType="fade" presentationStyle="fullScreen" onRequestClose={onClose} statusBarTranslucent>
      <View style={styles.screen}>
        <VideoView
          player={player}
          style={styles.video}
          contentFit="contain"
          nativeControls
          allowsPictureInPicture={false}
          fullscreenOptions={{ enable: false }}
        />
        <Pressable
          onPress={onClose}
          hitSlop={10}
          accessibilityLabel={t('close')}
          style={[styles.close, { top: insets.top + 10 }]}>
          <Ionicons name="close" size={26} color="#FFFFFF" />
        </Pressable>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    backgroundColor: '#000000',
  },
  video: {
    flex: 1,
  },
  close: {
    position: 'absolute',
    right: 16,
    alignItems: 'center',
    justifyContent: 'center',
    width: 42,
    height: 42,
    borderRadius: 21,
    backgroundColor: 'rgba(255, 255, 255, 0.2)',
  },
});
