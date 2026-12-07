import { Image } from 'expo-image';
import { router, type Href } from 'expo-router';
import { useState } from 'react';
import { FlatList, Pressable, StyleSheet, View } from 'react-native';

import type { Banner } from '@/data/products-api';
import { useSettings } from '@/settings/settings-context';

const GAP = 10;
// Banners are 2 to 1, as the admin site asks for (1200 x 600).
const ASPECT = 2;

type Props = {
  banners: Banner[];
  // How wide one banner is: the screen minus Home's side spaces.
  width: number;
};

// The pictures at the top of Home, such as "Eid collection" (added on the admin site's
// Banners page). Swipe sideways for the next one; a tap opens a store's page or a Home section.
export default function HomeBanners({ banners, width }: Props) {
  const { colors, isRTL, language } = useSettings();
  const [shown, setShown] = useState(0);

  if (banners.length === 0) {
    return null;
  }

  const step = width + GAP;

  return (
    <View style={styles.box}>
      {/* Left-to-right and mirrored ("inverted") for Arabic, like Home's other sideways rows. */}
      <FlatList
        horizontal
        inverted={isRTL}
        data={banners}
        keyExtractor={(item) => item.id}
        showsHorizontalScrollIndicator={false}
        snapToInterval={step}
        decelerationRate="fast"
        disableIntervalMomentum
        onMomentumScrollEnd={(event) => {
          const index = Math.round(event.nativeEvent.contentOffset.x / step);
          setShown(Math.max(0, Math.min(banners.length - 1, index)));
        }}
        ItemSeparatorComponent={() => <View style={{ width: GAP }} />}
        renderItem={({ item }) => (
          <Pressable
            disabled={!item.url}
            onPress={() => item.url && router.push(item.url as Href)}
            accessibilityRole={item.url ? 'button' : 'image'}
            accessibilityLabel={item.title[language]}
            style={({ pressed }) => [
              styles.banner,
              { width, height: width / ASPECT, backgroundColor: colors.surface },
              pressed && styles.pressed,
            ]}>
            <Image source={item.photo} style={styles.photo} contentFit="cover" transition={200} />
          </Pressable>
        )}
      />
      {banners.length > 1 && (
        <View style={[styles.dots, { flexDirection: isRTL ? 'row-reverse' : 'row' }]}>
          {banners.map((banner, index) => (
            <View
              key={banner.id}
              style={[
                styles.dot,
                { backgroundColor: index === shown ? colors.tint : colors.border },
                index === shown && styles.dotShown,
              ]}
            />
          ))}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    marginTop: 4,
    marginBottom: 16,
  },
  banner: {
    borderRadius: 14,
    overflow: 'hidden',
  },
  pressed: {
    opacity: 0.85,
  },
  photo: {
    width: '100%',
    height: '100%',
  },
  dots: {
    justifyContent: 'center',
    gap: 6,
    marginTop: 10,
  },
  dot: {
    width: 6,
    height: 6,
    borderRadius: 3,
  },
  dotShown: {
    width: 18,
  },
});
