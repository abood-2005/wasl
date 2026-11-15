import Ionicons from '@expo/vector-icons/Ionicons';
import { useEffect, useRef, useState } from 'react';
import { Animated, Easing, Pressable, StyleSheet, Text, View, type StyleProp, type ViewStyle } from 'react-native';

import { useSettings } from '@/settings/settings-context';

// "Deleted · Undo" shown for a few seconds after something is deleted, after the "undo notice"
// by dqnamo (a website component), redrawn for the app. The Undo button empties as the time
// runs out; then onExpire is called (that is when the deletion really happens).
type Props = {
  message: string;
  onUndo: () => void;
  onExpire: () => void;
  // How long Undo stays, in milliseconds.
  duration?: number;
  style?: StyleProp<ViewStyle>;
};

export default function UndoNotice({ message, onUndo, onExpire, duration = 5000, style }: Props) {
  const { colors, t } = useSettings();
  const [left] = useState(() => new Animated.Value(1));
  const [width, setWidth] = useState(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  // The latest callbacks, so a parent's new function each render doesn't restart the countdown.
  const callbacks = useRef({ onUndo, onExpire });
  useEffect(() => {
    callbacks.current = { onUndo, onExpire };
  }, [onUndo, onExpire]);

  useEffect(() => {
    Animated.timing(left, { toValue: 0, duration, easing: Easing.linear, useNativeDriver: false }).start();
    timer.current = setTimeout(() => {
      timer.current = null;
      callbacks.current.onExpire();
    }, duration);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [duration, left]);

  function undo() {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    left.stopAnimation();
    callbacks.current.onUndo();
  }

  const undoContent = (color: string) => (
    <>
      <Ionicons name="arrow-undo" size={14} color={color} />
      <Text style={[styles.undoText, { color }]}>{t('undo')}</Text>
    </>
  );

  return (
    <View
      accessibilityLiveRegion="polite"
      style={[styles.notice, { backgroundColor: colors.card, borderColor: colors.border }, style]}>
      <View style={styles.message}>
        <Ionicons name="checkmark-circle" size={18} color="#4CAF7A" />
        <Text numberOfLines={1} style={[styles.messageText, { color: colors.text }]}>
          {message}
        </Text>
      </View>

      <Pressable
        onPress={undo}
        hitSlop={6}
        accessibilityRole="button"
        accessibilityLabel={t('undo')}
        onLayout={(event) => setWidth(event.nativeEvent.layout.width)}
        style={[styles.undo, { borderColor: colors.border, backgroundColor: colors.background }]}>
        <View style={styles.undoRow}>{undoContent(colors.text)}</View>
        <Animated.View
          pointerEvents="none"
          style={[
            styles.countdown,
            { backgroundColor: colors.text, width: left.interpolate({ inputRange: [0, 1], outputRange: [0, width] }) },
          ]}>
          <View style={[styles.undoRow, styles.countdownRow, { width }]}>{undoContent(colors.background)}</View>
        </Animated.View>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  notice: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
    minHeight: 52,
    paddingVertical: 6,
    paddingStart: 14,
    paddingEnd: 6,
    borderRadius: 16,
    borderWidth: StyleSheet.hairlineWidth,
  },
  message: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  messageText: {
    flex: 1,
    fontSize: 15,
    fontWeight: '600',
    textAlign: 'left',
  },
  undo: {
    minWidth: 92,
    height: 38,
    justifyContent: 'center',
    overflow: 'hidden',
    borderRadius: 11,
    borderWidth: 1,
  },
  undoRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    paddingHorizontal: 12,
  },
  countdown: {
    position: 'absolute',
    top: 0,
    bottom: 0,
    start: 0,
    overflow: 'hidden',
  },
  countdownRow: {
    position: 'absolute',
    top: 0,
    bottom: 0,
    start: 0,
  },
  undoText: {
    fontSize: 14,
    fontWeight: '700',
  },
});
