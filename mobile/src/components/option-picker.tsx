import Ionicons from '@expo/vector-icons/Ionicons';
import { LinearGradient } from 'expo-linear-gradient';
import { useRef, useState } from 'react';
import { Animated, Modal, Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useSettings } from '@/settings/settings-context';

export type Option = {
  id: string;
  label: string;
};

type Props = {
  title: string;
  options: Option[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onClose: () => void;
};

// How tall the soft fades at the top and bottom of the list can get.
const MAX_FADE = 76;

// A list that slides up to choose one thing, such as a governorate. Shown only while open.
// The list softly fades out at the top and bottom where there is more to scroll to;
// each fade grows as you scroll away from that end and is gone once you reach it.
export default function OptionPicker({ title, options, selectedId, onSelect, onClose }: Props) {
  const { colors, isRTL, t } = useSettings();
  const insets = useSafeAreaInsets();
  const textAlign = 'left';

  // How far the list is scrolled, and how far it can be scrolled at most.
  const [scrollY] = useState(() => new Animated.Value(0));
  const [maxScroll] = useState(() => new Animated.Value(0));
  const sizes = useRef({ list: 0, content: 0 });

  function updateMaxScroll() {
    maxScroll.setValue(Math.max(0, sizes.current.content - sizes.current.list));
  }

  const topFade = scrollY.interpolate({
    inputRange: [0, MAX_FADE],
    outputRange: [0, MAX_FADE],
    extrapolate: 'clamp',
  });
  const bottomFade = Animated.subtract(maxScroll, scrollY).interpolate({
    inputRange: [0, MAX_FADE],
    outputRange: [0, MAX_FADE],
    extrapolate: 'clamp',
  });

  // The page color, and the same color see-through (the colors are #RRGGBB, so 00 makes them clear).
  const solid = colors.background;
  const clear = `${colors.background}00`;

  return (
    <Modal animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      {/* A modal is drawn outside the app's root view, so it needs its own direction. */}
      <View
        style={[
          styles.sheet,
          {
            backgroundColor: colors.background,
            direction: isRTL ? 'rtl' : 'ltr',
            paddingTop: Platform.OS === 'ios' ? 0 : insets.top,
          },
        ]}>
        <View style={[styles.header, { borderColor: colors.border }]}>
          <Text style={[styles.title, { color: colors.text }]}>{title}</Text>
          <Pressable onPress={onClose} hitSlop={12} accessibilityLabel={t('close')}>
            <Ionicons name="close" size={26} color={colors.text} />
          </Pressable>
        </View>

        <View style={styles.listFrame}>
          <Animated.FlatList
            data={options}
            keyExtractor={(option) => option.id}
            contentContainerStyle={[styles.listContent, { paddingBottom: insets.bottom + 16 }]}
            scrollEventThrottle={16}
            onScroll={Animated.event([{ nativeEvent: { contentOffset: { y: scrollY } } }], {
              useNativeDriver: false,
            })}
            onLayout={(event) => {
              sizes.current.list = event.nativeEvent.layout.height;
              updateMaxScroll();
            }}
            onContentSizeChange={(_width, height) => {
              sizes.current.content = height;
              updateMaxScroll();
            }}
            renderItem={({ item }) => {
              const selected = item.id === selectedId;
              return (
                <Pressable
                  onPress={() => onSelect(item.id)}
                  accessibilityState={{ selected }}
                  style={[
                    styles.row,
                    selected && { backgroundColor: colors.card },
                  ]}>
                  <Text style={[styles.label, { color: colors.text, textAlign }, selected && styles.selected]}>
                    {item.label}
                  </Text>
                  {selected && <Ionicons name="checkmark" size={22} color={colors.tint} />}
                </Pressable>
              );
            }}
          />

          <Animated.View style={[styles.fade, styles.fadeTop, { height: topFade }]}>
            <LinearGradient colors={[solid, clear]} style={StyleSheet.absoluteFill} />
          </Animated.View>
          <Animated.View style={[styles.fade, styles.fadeBottom, { height: bottomFade }]}>
            <LinearGradient colors={[clear, solid]} style={StyleSheet.absoluteFill} />
          </Animated.View>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  sheet: {
    flex: 1,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    padding: 16,
    borderBottomWidth: 1,
  },
  title: {
    fontSize: 18,
    fontWeight: '600',
  },
  listFrame: {
    flex: 1,
  },
  listContent: {
    paddingHorizontal: 10,
    paddingTop: 8,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 15,
  },
  label: {
    flex: 1,
    fontSize: 16,
  },
  selected: {
    fontWeight: '700',
  },
  fade: {
    position: 'absolute',
    left: 0,
    right: 0,
    pointerEvents: 'none',
  },
  fadeTop: {
    top: 0,
  },
  fadeBottom: {
    bottom: 0,
  },
});